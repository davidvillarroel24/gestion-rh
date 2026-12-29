"""
Mapa de licencias (D43): las AOP con ubicación, coloreadas por el tipo de su última licencia.

Lo ven los tres roles de licencias. Cada punto lleva solo los datos de las columnas que el rol puede ver (el funcionario
no ve la categoría si no la tiene habilitada, por ejemplo). Los filtros se aplican en el servidor y sirven igual para
el GeoJSON y para la descarga en Excel.
"""

import io
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from openpyxl import Workbook
from openpyxl.styles import Font

from core import alcance
from core.texto import normalizar
from territorio.models import Municipio

from . import tabla
from .models import AOP, Categoria, Sector, Tramite

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Colores para los tipos de licencia (se asignan por orden de nombre; el resto en gris).
PALETA = ["#1b6ca8", "#d1495b", "#2e933c", "#edae49", "#7b2d8b", "#00798c", "#e2711d", "#5c4d7d", "#8c564b", "#3d5a80"]
SIN_TIPO = "#888888"
# Dato del punto -> columna de la tabla que lo habilita.
DATOS = [("categoria", "categoria", "Tipo de licencia"), ("codigo", "codigo_licencia", "Código de licencia"),
         ("fecha", "fecha_resultado", "Fecha del resultado"), ("numero", "numero_asignado", "Número asignado"),
         ("sector", "sector", "Sector"), ("municipio", "municipios", "Municipio"),
         ("representante", "representante", "Representante legal")]


def _solo_licencias(usuario):
    if not alcance.ve_licencias(usuario):
        raise PermissionDenied


def _licencia(aop):
    """El trámite que representa la licencia de la AOP: el último con código de licencia o categoría final."""
    tramites = aop.tramites_mapa
    con_licencia = [t for t in tramites if t.codigo_licencia or (t.categoria_id and t.categoria.es_final)]
    elegidos = con_licencia or tramites
    return max(elegidos, key=lambda t: (t.fecha_resultado or t.fecha_presentacion or t.creado_en.date(), t.pk), default=None)


def _aops(filtros):
    qs = (AOP.objects.filter(eliminado=False, ubicacion__isnull=False)
          .select_related("sector", "representante")
          .prefetch_related("municipios",
                            Prefetch("tramites", to_attr="tramites_mapa",
                                     queryset=Tramite.objects.filter(eliminado=False).select_related("categoria"))))
    if filtros.get("sector"):
        qs = qs.filter(sector_id=filtros["sector"])
    if filtros.get("municipio"):
        qs = qs.filter(municipios=filtros["municipio"])
    if filtros.get("aop"):
        qs = qs.filter(pk=filtros["aop"])
    for palabra in normalizar(filtros.get("q", "")).split():
        qs = qs.filter(Q(clave__contains=palabra) | Q(tramites__codigo_licencia__icontains=palabra)
                       | Q(tramites__numero_asignado__icontains=palabra))
    return qs.distinct()


def _filtros(request, permitidas):
    g = request.GET
    filtros = {"q": g.get("q", "").strip(), "sector": tabla._entero(g.get("sector")),
               "municipio": tabla._entero(g.get("municipio")) if "municipios" in permitidas else None,
               "aop": tabla._entero(g.get("aop")),
               "categoria": tabla._entero(g.get("categoria")) if "categoria" in permitidas else None,
               "anio": tabla._entero(g.get("anio")) if "fecha_resultado" in permitidas else None}
    return filtros


def puntos(filtros, permitidas):
    """[(aop, licencia, datos)] que cumplen los filtros; datos solo con lo que el rol puede ver."""
    resultado = []
    for aop in _aops(filtros):
        lic = _licencia(aop)
        if filtros.get("categoria") and (lic is None or lic.categoria_id != filtros["categoria"]):
            continue
        if filtros.get("anio") and (lic is None or not lic.fecha_resultado or lic.fecha_resultado.year != filtros["anio"]):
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
        datos = {clave: valores[clave] for clave, columna, _ in DATOS if columna in permitidas}
        resultado.append((aop, lic, datos))
    return resultado


def _colores():
    nombres = list(Categoria.objects.filter(tramites__aop__ubicacion__isnull=False, tramites__eliminado=False)
                   .order_by("nombre").values_list("nombre", flat=True).distinct())
    return {n: PALETA[i] if i < len(PALETA) else SIN_TIPO for i, n in enumerate(nombres)}


@login_required
def mapa(request):
    usuario = request.user
    _solo_licencias(usuario)
    permitidas = set(tabla.columnas_permitidas(usuario))
    ve_tipo = "categoria" in permitidas
    colores = _colores() if ve_tipo else {}
    anios = sorted({f.year for f in Tramite.objects.filter(eliminado=False, aop__ubicacion__isnull=False)
                   .exclude(fecha_resultado=None).values_list("fecha_resultado", flat=True)}, reverse=True)
    return render(request, "licencias/mapa.html", {
        "configuracion": {
            "mapas_base": settings.MAPAS_BASE, "colores": colores, "sin_tipo": SIN_TIPO,
            "datos": reverse("licencias:mapa_datos"), "limites": reverse("territorio:capa_geojson", args=["municipios"]),
            "titulos": {clave: titulo for clave, columna, titulo in DATOS if columna in permitidas},
        },
        "categorias": Categoria.objects.filter(nombre__in=colores).order_by("nombre") if ve_tipo else [],
        "sectores": Sector.objects.filter(aops__isnull=False).distinct().order_by("nombre"),
        "municipios": Municipio.objects.order_by("nombre") if "municipios" in permitidas else [],
        "anios": anios if "fecha_resultado" in permitidas else [], "filtros": request.GET,
    })


@login_required
def mapa_datos(request):
    """GeoJSON de los puntos (con los filtros de la página), o Excel con ?excel=1."""
    usuario = request.user
    _solo_licencias(usuario)
    permitidas = set(tabla.columnas_permitidas(usuario))
    lista = puntos(_filtros(request, permitidas), permitidas)
    if request.GET.get("excel"):
        return _excel(lista, permitidas)
    features = [{
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [round(aop.ubicacion.x, 7), round(aop.ubicacion.y, 7)]},
        "properties": {"aop": aop.nombre, "url": reverse("licencias:aop", args=[aop.pk]), **datos},
    } for aop, _lic, datos in lista]
    return HttpResponse(json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
                        content_type="application/geo+json")


def _excel(lista, permitidas):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Licencias"
    columnas = [(c, t) for c, col, t in DATOS if col in permitidas]
    hoja.append(["ID AOP", "AOP"] + [t for _, t in columnas] + ["Latitud", "Longitud"])
    for c in hoja[1]:
        c.font = Font(bold=True)
    for aop, _lic, datos in lista:
        hoja.append([aop.pk, aop.nombre] + [datos[c] for c, _ in columnas]
                    + [round(aop.ubicacion.y, 7), round(aop.ubicacion.x, 7)])
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = 'attachment; filename="mapa_licencias.xlsx"'
    return respuesta
