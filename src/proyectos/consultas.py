"""
Consultas reutilizables (visor, reportes, exportaciones).

Los totales se calculan con subconsultas por proyecto: así un proyecto en
varios municipios nunca multiplica su monto al filtrar o agrupar (D10).
"""

from django.db.models import DecimalField, Exists, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from core import alcance

from .models import Avance, Desembolso, Financiamiento, Geometria, Medicion, Proyecto

DINERO = DecimalField(max_digits=16, decimal_places=2)


def _suma(qs, agrupar_por, campo):
    total = qs.values(agrupar_por).annotate(t=Sum(campo)).values("t")[:1]
    return Coalesce(Subquery(total, output_field=DINERO), Value(0, output_field=DINERO))


def con_totales(qs):
    """Agrega total_comprometido, total_desembolsado y ultimo_avance_fisico a un queryset de proyectos."""
    financiamientos = Financiamiento.objects.filter(proyecto=OuterRef("pk"))
    desembolsos = Desembolso.objects.filter(financiamiento__proyecto=OuterRef("pk"))
    ultimo_avance = Avance.objects.filter(proyecto=OuterRef("pk")).order_by("-fecha").values("fisico_pct")[:1]
    return qs.annotate(
        total_comprometido=_suma(financiamientos, "proyecto", "monto_comprometido"),
        total_desembolsado=_suma(desembolsos, "financiamiento__proyecto", "monto"),
        ultimo_avance_fisico=Subquery(ultimo_avance),
    )


def visibles(usuario):
    return alcance.filtrar(Proyecto.objects.vigentes(), usuario, "unidad", "municipios")


def gestiones(usuario):
    """Gestiones que tienen proyectos visibles para el usuario, la más reciente primero (para los filtros)."""
    anios = visibles(usuario).exclude(gestion=None).values_list("gestion", flat=True).distinct().order_by("-gestion")
    return [{"id": a, "nombre": str(a)} for a in anios]


def filtrar(qs, parametros):
    """
    Filtros comunes del visor, los reportes y la exportación:
    unidad, programa, tipo, estado, region, provincia, municipio, gestion (números), q (texto)
    e ids (selección del visor). Los numéricos aceptan varios valores separados por coma
    ("unidad=1,3": proyectos de cualquiera de las dos).
    Un valor no numérico en un filtro numérico se ignora (no da error).
    """
    campos = {"unidad": "unidad_id", "programa": "programa_id", "tipo": "tipo_id", "estado": "estado_id",
              "region": "municipios__region", "provincia": "municipios__provincia", "municipio": "municipios",
              "gestion": "gestion", "ids": "pk"}
    for parametro, campo in campos.items():
        valores = [int(x) for x in str(parametros.get(parametro) or "").split(",") if x.strip().isdigit()]
        if valores:
            qs = qs.filter(**{f"{campo}__in": valores})
    q = str(parametros.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(nombre__icontains=q) | Q(codigo__icontains=q) | Q(comunidad__icontains=q) | Q(sisin__icontains=q))
    return qs.distinct()


def completos(qs):
    """Para el mapa y la leyenda: proyectos con ubicación dibujada **y** con datos (meta o seguimiento de algún
    indicador). Así no hay áreas sumadas sin nada en el mapa (ej. un plan sin puntos) ni puntos que suman 0.
    En las unidades que no cargan indicadores (ningún proyecto con datos, ej. Residuos Sólidos) basta la ubicación.
    Los demás siguen en la tabla de atributos."""
    con_datos = Medicion.objects.filter(desagregacion=None, momento__in=(Medicion.META, Medicion.SEGUIMIENTO))
    unidades_con_datos = con_datos.values("proyecto__unidad")
    return qs.filter(Exists(Geometria.objects.filter(proyecto=OuterRef("pk")))).filter(
        Exists(con_datos.filter(proyecto=OuterRef("pk"))) | ~Q(unidad__in=unidades_con_datos))
