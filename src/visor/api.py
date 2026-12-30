"""
API JSON del visor. Todo filtrado por el alcance del usuario (core.alcance).

GET    /visor/api/config/                 mapas base, unidades, catálogos, permisos
GET    /visor/api/geometrias/?unidad=&estado=&municipio=&gestion=&q=&bbox=   GeoJSON
POST   /visor/api/geometrias/             crea una geometría dibujada en el mapa
PATCH  /visor/api/geometrias/<id>/        cambia forma, tipo o nombre
DELETE /visor/api/geometrias/<id>/
GET    /visor/api/proyectos/?…            filas de la tabla de atributos
GET    /visor/api/proyectos/<id>/         ficha para "Identificar"
GET    /visor/api/logos/                  logotipos (todos, para quien los administra)
POST   /visor/api/logos/                  sube uno (multipart: nombre, imagen)
PATCH  /visor/api/logos/<id>/             cambia nombre, activo u orden
DELETE /visor/api/logos/<id>/
"""

import json
import zlib

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.gis.geos import GEOSException, GEOSGeometry, Polygon
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core import alcance
from core.models import Logo
from proyectos import consultas
from proyectos.models import EstadoProyecto, Geometria, Programa, Proyecto, TipoElemento
from reportes.ficha import valores_indicadores
from licencias.mapa import config_visor as licencias_visor
from territorio.models import Municipio, Provincia, Region
from territorio.servicios import departamento


def _error(mensaje, status=400, **extra):
    return JsonResponse({"error": mensaje, **extra}, status=status)


def _cuerpo(request):
    try:
        return json.loads(request.body or "{}")
    except ValueError:
        return None


def _num(valor):
    return float(valor) if valor is not None else None


def _errores_validacion(e):
    return {campo: [str(m) for m in mensajes] for campo, mensajes in e.message_dict.items()}


@login_required
def config(request):
    u = request.user
    limite = departamento()
    unidades = alcance.unidades_visibles(u).filter(activo=True)
    licencias = licencias_visor(u)
    municipios = alcance.municipios_visibles(u)
    if licencias and not alcance.ve_proyectos(u):
        municipios = Municipio.objects.all()  # roles de licencias sin proyectos: filtran sus licencias por municipio
    return JsonResponse({
        "usuario": {"nombre": u.get_full_name() or u.username, "roles": sorted(alcance.nombres_de_roles(u))},
        "mapas_base": settings.MAPAS_BASE,
        "extension": limite.extent if limite else None,  # [oeste, sur, este, norte]
        "unidades": [{"id": x.id, "nombre": x.nombre} for x in unidades],
        "estados": [{"id": x.id, "nombre": x.nombre} for x in EstadoProyecto.objects.filter(activo=True)],
        "programas": [{"id": x.id, "nombre": x.nombre, "unidad": x.unidad_id}
                      for x in Programa.objects.filter(activo=True, unidad__in=unidades).order_by("nombre")],
        # Con su provincia y región: los filtros del visor van en cascada (Región → Provincia → Municipio).
        "municipios": [{"id": m.id, "nombre": m.nombre, "provincia": m.provincia_id, "region": m.region_id}
                       for m in municipios.order_by("nombre")],
        "provincias": [{"id": p.id, "nombre": p.nombre} for p in Provincia.objects.order_by("nombre")],
        "regiones": [{"id": r.id, "nombre": r.nombre} for r in Region.objects.order_by("nombre")],
        "gestiones": consultas.gestiones(u),
        # Logotipos para la imagen exportada (se suben en Administración → Logotipos).
        "logos": [_logo(x) for x in Logo.objects.filter(activo=True)],
        "tipos_elemento": [
            {"id": t.id, "nombre": t.nombre, "unidad": t.unidad_id, "tipo_geometria": t.tipo_geometria}
            for t in TipoElemento.objects.filter(activo=True, unidad__in=unidades)
        ],
        # Capa de licencias de la unidad dueña de los trámites (D46); None si no la ve.
        "licencias": licencias,
        "permisos": {
            "proyectos": alcance.ve_proyectos(u),
            "crear_geometria": u.has_perm("proyectos.add_geometria"),
            "editar_geometria": u.has_perm("proyectos.change_geometria"),
            "borrar_geometria": u.has_perm("proyectos.delete_geometria"),
            "crear_proyecto": u.has_perm("proyectos.add_proyecto"),
            "administracion": alcance.es_administrador(u),
            "logos": u.has_perm("core.change_logo"),
            "borrar_logos": u.has_perm("core.delete_logo"),
            "licencias": alcance.ve_licencias(u),
            "administra_licencias": alcance.administra_licencias(u),
            "ve_plazos_licencias": alcance.ve_todas_columnas_licencias(u),
        },
    })


def _logo(x):
    # «v» cambia con el archivo: si se reemplaza la imagen, el navegador no usa la copia guardada.
    url = f'{reverse("core:logo", args=[x.pk])}?v={zlib.crc32(x.imagen.name.encode()):x}'
    return {"id": x.id, "nombre": x.nombre, "url": url, "activo": x.activo, "orden": x.orden}


@login_required
@require_http_methods(["GET", "POST"])
def logos(request):
    """Logotipos para la imagen exportada: los administra quien tenga el permiso (sin entrar a la administración)."""
    if not request.user.has_perm("core.change_logo"):
        return _error("Su rol no permite administrar logotipos.", 403)
    if request.method == "GET":
        return JsonResponse([_logo(x) for x in Logo.objects.all()], safe=False)
    if not request.user.has_perm("core.add_logo"):
        return _error("Su rol no permite subir logotipos.", 403)
    imagen = request.FILES.get("imagen")
    if imagen is None:
        return _error("Falta la imagen.")
    nombre = (request.POST.get("nombre") or "").strip() or imagen.name.rsplit(".", 1)[0]
    ultimo = Logo.objects.order_by("-orden").values_list("orden", flat=True).first()
    obj = Logo(nombre=nombre[:80], imagen=imagen, orden=(ultimo or 0) + 1)
    try:
        obj.full_clean()
    except ValidationError as e:
        return _error("No se pudo subir.", 400, detalle=_errores_validacion(e))
    obj.save()
    return JsonResponse(_logo(obj), status=201)


@login_required
@require_http_methods(["PATCH", "DELETE"])
def logo(request, pk):
    obj = Logo.objects.filter(pk=pk).first()
    if obj is None:
        raise Http404
    if request.method == "DELETE":
        if not request.user.has_perm("core.delete_logo"):
            return _error("Su rol no permite borrar logotipos.", 403)
        archivo = obj.imagen
        obj.delete()
        archivo.delete(save=False)  # sin dejar la imagen huérfana en media/logos
        return JsonResponse({"ok": True})
    if not request.user.has_perm("core.change_logo"):
        return _error("Su rol no permite cambiar logotipos.", 403)
    datos = _cuerpo(request)
    if datos is None:
        return _error("JSON inválido.")
    if "nombre" in datos:
        obj.nombre = str(datos["nombre"]).strip()[:80]
    if "activo" in datos:
        obj.activo = bool(datos["activo"])
    if "orden" in datos:
        try:
            obj.orden = max(0, int(datos["orden"]))
        except (TypeError, ValueError):
            return _error("Orden inválido.")
    try:
        obj.full_clean()
    except ValidationError as e:
        return _error("No se pudo guardar.", 400, detalle=_errores_validacion(e))
    obj.save()
    return JsonResponse(_logo(obj))


def _feature(g):
    p = g.proyecto
    return {
        "type": "Feature",
        "id": g.id,
        "geometry": json.loads(g.geom.geojson),
        "properties": {
            "id": g.id, "nombre": g.nombre, "tipo_elemento": g.tipo_elemento.nombre, "tipo_elemento_id": g.tipo_elemento_id,
            "proyecto_id": p.id, "codigo": p.codigo, "proyecto": p.nombre,
            "unidad_id": p.unidad_id, "unidad": p.unidad.nombre,
            "estado": p.estado.nombre if p.estado_id else None,
        },
    }


def _geometrias_visibles(usuario):
    return Geometria.objects.filter(proyecto__in=consultas.visibles(usuario)).select_related(
        "proyecto__unidad", "proyecto__estado", "tipo_elemento")


@login_required
@require_http_methods(["GET", "POST"])
def geometrias(request):
    if request.method == "POST":
        return _crear_geometria(request)
    if not request.user.has_perm("proyectos.view_geometria"):
        return _error("Sin permiso", 403)
    proyectos = consultas.filtrar(consultas.visibles(request.user), request.GET)
    if request.GET.get("completos"):  # el mapa: solo proyectos con ubicación y datos
        proyectos = consultas.completos(proyectos)
    qs = _geometrias_visibles(request.user).filter(proyecto__in=proyectos)
    if request.GET.get("proyecto"):
        qs = qs.filter(proyecto_id=request.GET["proyecto"])
    if request.GET.get("bbox"):
        try:
            qs = qs.filter(geom__intersects=Polygon.from_bbox([float(v) for v in request.GET["bbox"].split(",")]))
        except (ValueError, TypeError):
            return _error("bbox inválido: oeste,sur,este,norte")
    return JsonResponse({"type": "FeatureCollection", "features": [_feature(g) for g in qs]})


def _leer_geom(valor):
    try:
        geom = GEOSGeometry(json.dumps(valor), srid=4326)
    except (GEOSException, ValueError, TypeError):
        raise ValidationError({"geom": "Geometría inválida."})
    if geom.geom_type == "MultiPoint" and len(geom) == 1:
        geom = geom[0]
    return geom


def _guardar(geometria):
    geometria.full_clean()
    geometria.save()
    proyecto = geometria.proyecto
    if not proyecto.municipios.exists():
        proyecto.municipios.add(*geometria.municipios_que_toca())


def _crear_geometria(request):
    if not request.user.has_perm("proyectos.add_geometria"):
        return _error("Su rol no permite dibujar geometrías.", 403)
    datos = _cuerpo(request)
    if datos is None:
        return _error("JSON inválido.")
    proyecto = consultas.visibles(request.user).filter(pk=datos.get("proyecto")).first()
    if proyecto is None:
        return _error("Proyecto inexistente o fuera de su alcance.", 404)
    tipo = TipoElemento.objects.filter(pk=datos.get("tipo_elemento"), activo=True).first()
    if tipo is None:
        return _error("Tipo de elemento inexistente.")
    try:
        g = Geometria(proyecto=proyecto, tipo_elemento=tipo, nombre=str(datos.get("nombre", ""))[:150],
                      geom=_leer_geom(datos.get("geometry")))
        _guardar(g)
    except ValidationError as e:
        return _error("No se pudo guardar.", 400, detalle=_errores_validacion(e))
    return JsonResponse(_feature(g), status=201)


@login_required
@require_http_methods(["PATCH", "DELETE"])
def geometria(request, pk):
    g = _geometrias_visibles(request.user).filter(pk=pk).first()
    if g is None:
        raise Http404
    if request.method == "DELETE":
        if not request.user.has_perm("proyectos.delete_geometria"):
            return _error("Su rol no permite borrar geometrías.", 403)
        g.delete()
        return JsonResponse({"ok": True})

    if not request.user.has_perm("proyectos.change_geometria"):
        return _error("Su rol no permite editar geometrías.", 403)
    datos = _cuerpo(request)
    if datos is None:
        return _error("JSON inválido.")
    try:
        if "geometry" in datos:
            g.geom = _leer_geom(datos["geometry"])
        if "tipo_elemento" in datos:
            g.tipo_elemento = TipoElemento.objects.get(pk=datos["tipo_elemento"], activo=True)
        if "nombre" in datos:
            g.nombre = str(datos["nombre"])[:150]
        _guardar(g)
    except TipoElemento.DoesNotExist:
        return _error("Tipo de elemento inexistente.")
    except ValidationError as e:
        return _error("No se pudo guardar.", 400, detalle=_errores_validacion(e))
    return JsonResponse(_feature(g))


@login_required
def proyectos(request):
    """Filas de la tabla de atributos."""
    if not request.user.has_perm("proyectos.view_proyecto"):
        return _error("Sin permiso", 403)
    qs = consultas.con_totales(consultas.filtrar(consultas.visibles(request.user), request.GET))
    qs = qs.select_related("unidad", "estado", "programa", "tipo").prefetch_related("municipios")
    completos = set(consultas.completos(qs.model.objects.filter(pk__in=qs.values("pk"))).values_list("pk", flat=True))
    filas = []
    for p in qs.order_by("codigo"):
        costo, pagado = p.total_comprometido, p.total_desembolsado
        filas.append({
            "id": p.id, "codigo": p.codigo, "nombre": p.nombre, "unidad_id": p.unidad_id, "unidad": p.unidad.nombre,
            "programa": p.programa.nombre if p.programa_id else "", "tipo": p.tipo.nombre if p.tipo_id else "",
            "estado": p.estado.nombre if p.estado_id else "", "gestion": p.gestion,
            "municipios": ", ".join(m.nombre for m in p.municipios.all()),
            "municipio_ids": [m.id for m in p.municipios.all()],
            "costo_total": _num(costo), "desembolsado": _num(pagado),
            "avance_financiero": round(float(pagado) * 100 / float(costo), 1) if costo else None,
            "avance_fisico": _num(p.ultimo_avance_fisico),
            "completo": p.id in completos,  # con ubicación y datos: el que se dibuja con «solo completos»
        })
    return JsonResponse({"filas": filas})


@login_required
def resumen(request):
    """Leyenda del visor: por unidad, cuántos proyectos (y cuántos sin ubicación), geometrías por forma, proyectos por
    tipo e indicadores sumados (último seguimiento o, si no hay, la meta: lo mismo que la ficha técnica).
    Mismos filtros que las geometrías; con ids= (lo que se ve en pantalla) cuenta solo esos proyectos.
    Con detalle=1, además cada proyecto con sus municipios y sus valores: la leyenda arma con eso las sumas por
    municipio y los subtotales por grupo sin contar dos veces un proyecto de varios municipios."""
    if not request.user.has_perm("proyectos.view_proyecto"):
        return _error("Sin permiso", 403)
    proyectos = consultas.filtrar(consultas.visibles(request.user), request.GET)
    filas = list(proyectos.values_list("id", "unidad_id", "tipo__nombre"))
    unidades = {}

    def de(unidad):
        return unidades.setdefault(unidad, {"id": unidad, "proyectos": 0, "sin_ubicacion": 0, "incompletos": 0, "tipos": {},
                                            "geometrias": {"Point": 0, "LineString": 0, "Polygon": 0}, "indicadores": {}})

    if request.GET.get("completos"):  # como el mapa: los que no tienen ubicación y datos solo se cuentan aparte
        dejar = set(consultas.completos(proyectos).values_list("pk", flat=True))
        for pk, unidad, _ in filas:
            de(unidad)["incompletos"] += pk not in dejar
        filas = [f for f in filas if f[0] in dejar]
    ids = [pk for pk, _, _ in filas]
    unidad_de = {pk: unidad for pk, unidad, _ in filas}

    con_ubicacion = set()
    for pk, forma in Geometria.objects.filter(proyecto_id__in=ids).values_list("proyecto_id", "tipo_elemento__tipo_geometria"):
        de(unidad_de[pk])["geometrias"][forma] = de(unidad_de[pk])["geometrias"].get(forma, 0) + 1
        con_ubicacion.add(pk)
    for pk, unidad, tipo in filas:
        u = de(unidad)
        u["proyectos"] += 1
        u["sin_ubicacion"] += pk not in con_ubicacion
        u["tipos"][tipo or "Sin tipo"] = u["tipos"].get(tipo or "Sin tipo", 0) + 1
    detalle = {pk: {"id": pk, "municipios": [], "valores": {}} for pk in ids} if request.GET.get("detalle") else None
    for (pk, nombre), (valor, unidad_medida, es_meta) in valores_indicadores(ids).items():
        fila = de(unidad_de[pk])["indicadores"].setdefault(
            nombre, {"nombre": nombre, "valor": 0.0, "unidad": unidad_medida, "incluye_metas": False})
        fila["valor"] += float(valor)
        fila["incluye_metas"] |= es_meta
        if detalle is not None:
            detalle[pk]["valores"][nombre] = [float(valor), es_meta]
    if detalle is not None:
        for pk, municipio in Proyecto.municipios.through.objects.filter(proyecto_id__in=ids).values_list(
                "proyecto_id", "municipio_id"):
            detalle[pk]["municipios"].append(municipio)
        for pk, d in detalle.items():
            de(unidad_de[pk]).setdefault("detalle", []).append(d)
    for u in unidades.values():
        u["tipos"] = [{"nombre": k, "cantidad": v} for k, v in sorted(u["tipos"].items(), key=lambda x: (-x[1], x[0]))]
        u["indicadores"] = sorted(u["indicadores"].values(), key=lambda x: x["nombre"])
    return JsonResponse({"unidades": list(unidades.values())})


@login_required
def proyecto(request, pk):
    """Ficha que muestra "Identificar"."""
    p = consultas.con_totales(consultas.visibles(request.user)).filter(pk=pk).first()
    if p is None:
        raise Http404
    u = request.user
    ultimo = p.eventos.select_related("tipo").first()
    datos = {
        "id": p.id, "codigo": p.codigo, "nombre": p.nombre, "unidad": p.unidad.nombre,
        "programa": str(p.programa or ""), "tipo": str(p.tipo or ""), "estado": str(p.estado or ""),
        "gestion": p.gestion, "sisin": p.sisin, "comunidad": p.comunidad,
        "municipios": [m.nombre for m in p.municipios.all()],
        "municipio_ids": [m.id for m in p.municipios.all()],
        "fecha_orden_proceder": p.fecha_orden_proceder, "fecha_conclusion": p.fecha_conclusion, "plazo_dias": p.plazo_dias,
        "costo_total": _num(p.total_comprometido), "desembolsado": _num(p.total_desembolsado),
        "avance_fisico": _num(p.ultimo_avance_fisico),
        "avance_financiero": _num(p.avance_financiero),
        "financiamiento": [{"entidad": f.entidad.nombre, "comprometido": _num(f.monto_comprometido), "desembolsado": _num(f.desembolsado)}
                           for f in p.financiamientos.select_related("entidad")],
        "ultimo_evento": {"fecha": ultimo.fecha, "tipo": ultimo.tipo.nombre, "descripcion": ultimo.descripcion} if ultimo else None,
        "mediciones": [{"indicador": str(m.indicador), "desagregacion": str(m.desagregacion or ""), "momento": m.get_momento_display(),
                        "fecha": m.fecha, "valor": _num(m.valor)}
                       for m in p.mediciones.select_related("indicador", "desagregacion")],
        "documentos": [{"nombre": str(d), "tipo": str(d.tipo or ""), "url": reverse("proyectos:descargar_documento", args=[d.pk])}
                       for d in p.documentos.select_related("tipo")] if u.has_perm("proyectos.view_documento") else [],
        # Edita quien puede cambiar el proyecto o cargar algo de lo que cuelga de él (encargado municipal: mediciones, bitácora…).
        "puede_editar": any(u.has_perm(f"proyectos.{x}") for x in ("change_proyecto", "add_medicion", "add_evento", "add_documento")),
    }
    return JsonResponse(datos)
