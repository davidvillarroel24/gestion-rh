"""
Licencias en el visor (D46, corrige D43): las AOP con ubicación son una capa más del visor, dentro de la unidad dueña
de los trámites (Fiscalización, `settings.LICENCIAS_UNIDAD`), coloreadas por el tipo de su última licencia.

La ven los roles de licencias y quien ve esa unidad en el visor (Consulta, Administrador, técnicos de la unidad, un
Director general con acceso a todo). Cada punto lleva solo lo que el usuario puede ver: los roles de licencias, las
columnas de su rol; los demás, los datos de la licencia sin datos personales (representante). El encargado municipal
ve solo las licencias de sus municipios.

Se aplican los filtros del visor que tienen sentido para una licencia: unidad (si se eligió otra, no se muestran),
región, provincia, municipio, gestión (año del resultado) y texto. Sirven igual para el GeoJSON y para el Excel.
"""

import io
import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch, Q
from django.http import HttpResponse
from django.urls import reverse
from openpyxl import Workbook
from openpyxl.styles import Font

from core import alcance, coordenadas
from core.texto import normalizar

from . import tabla
from .models import AOP, Categoria, Tramite

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Colores para los tipos de licencia (se asignan por orden de nombre; el resto en gris).
PALETA = ["#1b6ca8", "#d1495b", "#2e933c", "#edae49", "#7b2d8b", "#00798c", "#e2711d", "#5c4d7d", "#8c564b", "#3d5a80"]
SIN_TIPO = "#888888"
# Dato del punto -> columna de la tabla que lo habilita.
DATOS = [("categoria", "categoria", "Tipo de licencia"), ("codigo", "codigo_licencia", "Código de licencia"),
         ("fecha", "fecha_resultado", "Fecha del resultado"), ("numero", "numero_asignado", "Número asignado"),
         ("sector", "sector", "Sector"), ("municipio", "municipios", "Municipio"),
         ("representante", "representante", "Representante legal")]
# Quien ve la capa por la unidad (sin rol de licencias): la licencia, sin datos personales.
COLUMNAS_SIN_ROL = {"categoria", "codigo_licencia", "fecha_resultado", "numero_asignado", "sector", "municipios"}


def columnas(usuario):
    if alcance.ve_licencias(usuario):
        return set(tabla.columnas_permitidas(usuario))
    return set(COLUMNAS_SIN_ROL)


def _ids(valor):
    return [int(x) for x in str(valor or "").split(",") if x.strip().isdigit()]


def _licencia(aop):
    """El trámite que representa la licencia de la AOP: el último con código de licencia o categoría final."""
    tramites = aop.tramites_mapa
    con_licencia = [t for t in tramites if t.codigo_licencia or (t.categoria_id and t.categoria.es_final)]
    elegidos = con_licencia or tramites
    return max(elegidos, key=lambda t: (t.fecha_resultado or t.fecha_presentacion or t.creado_en.date(), t.pk), default=None)


def _aops(usuario, g):
    qs = (AOP.objects.filter(eliminado=False, ubicacion__isnull=False)
          .select_related("sector", "representante")
          .prefetch_related("municipios",
                            Prefetch("tramites", to_attr="tramites_mapa",
                                     queryset=Tramite.objects.filter(eliminado=False).select_related("categoria"))))
    municipios = alcance.municipios_licencias_en_mapa(usuario)
    if municipios is not None:
        qs = qs.filter(municipios__in=municipios)
    for parametro, campo in (("region", "municipios__region"), ("provincia", "municipios__provincia"),
                             ("municipio", "municipios"), ("aop", "pk")):
        valores = _ids(g.get(parametro))
        if valores:
            qs = qs.filter(**{f"{campo}__in": valores})
    for palabra in normalizar(g.get("q", "")).split():
        qs = qs.filter(Q(clave__contains=palabra) | Q(tramites__codigo_licencia__icontains=palabra)
                       | Q(tramites__numero_asignado__icontains=palabra))
    return qs.distinct()


def puntos(usuario, g):
    """[(aop, datos)] de la capa con los filtros del visor; datos solo con lo que el usuario puede ver."""
    unidades = _ids(g.get("unidad"))
    unidad = alcance.unidad_licencias()
    if unidades and (unidad is None or unidad.pk not in unidades):
        return []   # se filtró por otras unidades
    permitidas = columnas(usuario)
    anios = set(_ids(g.get("gestion"))) if "fecha_resultado" in permitidas else set()
    resultado = []
    for aop in _aops(usuario, g):
        lic = _licencia(aop)
        if anios and (lic is None or not lic.fecha_resultado or lic.fecha_resultado.year not in anios):
            continue
        valores = {
            "categoria": lic.categoria.nombre if lic and lic.categoria_id else "",
            "codigo": lic.codigo_licencia if lic else "",
            "fecha": lic.fecha_resultado.strftime("%d/%m/%Y") if lic and lic.fecha_resultado else "",
            "numero": lic.numero_asignado if lic else "",
            "sector": aop.sector.nombre if aop.sector_id else "",
            "municipio": ", ".join(m.nombre for m in aop.municipios.all()),
            "representante": aop.representante.nombre if aop.representante_id else "",
        }
        resultado.append((aop, {clave: valores[clave] for clave, columna, _ in DATOS if columna in permitidas}))
    return resultado


def colores():
    nombres = list(Categoria.objects.filter(tramites__aop__ubicacion__isnull=False, tramites__eliminado=False)
                   .order_by("nombre").values_list("nombre", flat=True).distinct())
    return {n: PALETA[i] if i < len(PALETA) else SIN_TIPO for i, n in enumerate(nombres)}


def config_visor(usuario):
    """Lo que el visor necesita para dibujar la capa (None si el usuario no la ve)."""
    if not alcance.ve_licencias_en_mapa(usuario):
        return None
    unidad = alcance.unidad_licencias()
    permitidas = columnas(usuario)
    return {
        "nombre": f"{unidad.nombre if unidad else 'Fiscalización'} – licencias",
        "unidad": unidad.pk if unidad else None,
        "datos": reverse("licencias:mapa_datos"),
        "colores": colores() if "categoria" in permitidas else {},
        "sin_tipo": SIN_TIPO,
        "titulos": {clave: titulo for clave, columna, titulo in DATOS if columna in permitidas},
    }


@login_required
def mapa_datos(request):
    """GeoJSON de la capa de licencias del visor (con sus filtros), o Excel con ?excel=1."""
    usuario = request.user
    if not alcance.ve_licencias_en_mapa(usuario):
        raise PermissionDenied
    lista = puntos(usuario, request.GET)
    if request.GET.get("excel"):
        return _excel(lista, columnas(usuario))
    con_ficha = alcance.ve_licencias(usuario)
    features = [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [round(aop.ubicacion.x, 7), round(aop.ubicacion.y, 7)]},
        "properties": {"id": aop.pk, "aop": aop.nombre, **datos,
                       **({"url": reverse("licencias:aop", args=[aop.pk])} if con_ficha else {})},
    } for aop, datos in lista]
    return HttpResponse(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
                        content_type="application/geo+json")


def _excel(lista, permitidas):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Licencias"
    cols = [(c, t) for c, col, t in DATOS if col in permitidas]
    hoja.append(["ID AOP", "AOP"] + [t for _, t in cols] + coordenadas.COLUMNAS_EXCEL)
    for c in hoja[1]:
        c.font = Font(bold=True)
    for aop, datos in lista:
        hoja.append([aop.pk, aop.nombre] + [datos[c] for c, _ in cols] + coordenadas.columnas_excel(aop.ubicacion))
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = 'attachment; filename="licencias_mapa.xlsx"'
    return respuesta
