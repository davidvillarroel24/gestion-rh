"""
Alertas de licencias (etapa 11.6, §11.5): se calculan al consultar, sin tareas programadas.

- **Vencido**: pasó la fecha de inicio + los días de su categoría (presentación o resultado,
  calendario o hábiles). **Por vencer**: faltan `dias_aviso` días o menos. Las categorías sin
  días o «es final» no generan alertas.
- Un trámite **superado** no alerta: la misma AOP presentó después otro trámite del mismo tipo de
  documento (o alguno de los dos no tiene tipo). Es el caso de un «OBS.» al que siguió el
  reingreso: en la planilla, 10.378 de los 13.717 «OBS.» tienen un trámite posterior.
- **IMA no presentado**: AOP que presentó un documento anual (periodicidad «anual») el año pasado
  y todavía no este año.
- **Carpetas fuera de plazo**: préstamos sin devolver hace más de `dias_prestamo` días (Plazos y alertas, D44).
- Los días, el aviso previo y la base legal de cada categoría se editan en «Plazos y alertas» (D44); una categoría
  sin días configurados no alerta y aparece allí como «sin plazo configurado».
- **Datos por revisar**: trámites con un valor que no coincide con la configuración (revisor, 11.5).

El contador de la barra se guarda unos minutos en la caché; la página de alertas siempre calcula.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.core.cache import cache
from django.db.models import Max, Q

from .models import Categoria, ConfiguracionLicencias, Feriado, PrestamoCarpeta, TipoDocumentoAmbiental, Tramite
from .plazos import sumar_dias

CLAVE_CACHE = "licencias:alertas:contador"
SEGUNDOS_CACHE = 300
LISTAS_REVISION = ("categoria", "tipo_documento", "tipo_ingreso")


def _orden(fecha, pk):
    """Orden cronológico de los trámites de una AOP (sin fecha = al principio; a igual fecha, por id)."""
    return (fecha or date.min, pk)


def superados(filas, todas=None):
    """ids de `filas` (dicts con id, aop_id, tipo_documento_id, fecha_presentacion) que tienen un
    trámite posterior de la misma AOP y del mismo tipo de documento (o sin tipo en alguno de los dos)."""
    filas = list(filas)
    if not filas:
        return set()
    if todas is None:
        aops = {f["aop_id"] for f in filas}
        todas = Tramite.objects.filter(eliminado=False)
        if len(aops) <= 500:
            todas = todas.filter(aop_id__in=aops)
        todas = todas.values("id", "aop_id", "tipo_documento_id", "fecha_presentacion")
    # Por AOP: el último trámite de cada tipo y el último de todos (para los que no tienen tipo).
    ultimo_tipo, ultimo = {}, {}
    for t in todas:
        orden, aop = _orden(t["fecha_presentacion"], t["id"]), t["aop_id"]
        clave = (aop, t["tipo_documento_id"])
        ultimo_tipo[clave] = max(ultimo_tipo.get(clave, orden), orden)
        ultimo[aop] = max(ultimo.get(aop, orden), orden)
    resultado = set()
    for f in filas:
        orden, aop, tipo = _orden(f["fecha_presentacion"], f["id"]), f["aop_id"], f["tipo_documento_id"]
        if tipo is None:
            posterior = ultimo.get(aop, orden) > orden
        else:
            posterior = (ultimo_tipo.get((aop, tipo), orden) > orden
                         or ultimo_tipo.get((aop, None), orden) > orden)
        if posterior:
            resultado.add(f["id"])
    return resultado


@dataclass
class Plazo:
    id: int
    vence: date
    dias: int  # vencidos: días de atraso; por vencer: días que faltan


def plazos(hoy=None):
    """(vencidos, por_vencer): listas de Plazo, los más recientes primero."""
    hoy = hoy or date.today()
    aviso = ConfiguracionLicencias.actual().dias_aviso
    categorias = {c.pk: c for c in Categoria.objects.filter(dias__isnull=False, es_final=False)}
    if not categorias:
        return [], []
    candidatos = list(Tramite.objects.filter(eliminado=False, categoria_id__in=categorias).values(
        "id", "aop_id", "tipo_documento_id", "fecha_presentacion", "fecha_resultado", "categoria_id"))
    feriados = set(Feriado.objects.values_list("fecha", flat=True))
    fuera = superados(candidatos)
    vencidos, por_vencer = [], []
    for t in candidatos:
        if t["id"] in fuera:
            continue
        c = categorias[t["categoria_id"]]
        inicio = t["fecha_resultado"] if c.contar_desde == Categoria.RESULTADO else t["fecha_presentacion"]
        if inicio is None:
            continue
        vence = sumar_dias(inicio, c.dias, c.dias_habiles, feriados)
        if vence < hoy:
            vencidos.append(Plazo(t["id"], vence, (hoy - vence).days))
        elif vence <= hoy + timedelta(days=c.dias_aviso if c.dias_aviso is not None else aviso):
            por_vencer.append(Plazo(t["id"], vence, (vence - hoy).days))
    vencidos.sort(key=lambda p: (p.vence, p.id), reverse=True)
    por_vencer.sort(key=lambda p: (p.vence, p.id))
    return vencidos, por_vencer


@dataclass
class Anual:
    aop_id: int
    aop: str
    tipo: str
    ultima: date
    tramite_id: int


def anuales_pendientes(hoy=None):
    """AOP que presentaron un documento anual el año pasado y todavía no este año."""
    hoy = hoy or date.today()
    tipos = {t.pk: t.sigla or t.nombre for t in TipoDocumentoAmbiental.objects.filter(periodicidad=TipoDocumentoAmbiental.ANUAL)}
    if not tipos:
        return []
    ultimas = (Tramite.objects.filter(eliminado=False, tipo_documento_id__in=tipos, fecha_presentacion__isnull=False)
               .values("aop_id", "tipo_documento_id").annotate(ultima=Max("fecha_presentacion"))
               .filter(ultima__year=hoy.year - 1))
    pares = {(u["aop_id"], u["tipo_documento_id"]): u["ultima"] for u in ultimas}
    if not pares:
        return []
    resultado = []
    ultimos = (Tramite.objects.filter(eliminado=False, tipo_documento_id__in=tipos, aop_id__in={a for a, _ in pares},
                                      fecha_presentacion__year=hoy.year - 1)
               .order_by("aop_id", "tipo_documento_id", "-fecha_presentacion", "-id")
               .values_list("aop_id", "tipo_documento_id", "id", "aop__nombre"))
    vistos = set()
    for aop_id, tipo_id, pk, nombre in ultimos:
        if (aop_id, tipo_id) in pares and (aop_id, tipo_id) not in vistos:
            vistos.add((aop_id, tipo_id))
            resultado.append(Anual(aop_id, nombre, tipos[tipo_id], pares[(aop_id, tipo_id)], pk))
    resultado.sort(key=lambda a: (a.ultima, a.aop))
    return resultado


def por_revisar():
    """Trámites con algún valor de lista que no coincide con la configuración o marcados por revisar (se ven en el revisor)."""
    condicion = Q()
    for campo in LISTAS_REVISION:
        condicion |= Q(**{f"{campo}__isnull": True, "texto_original__has_key": campo})
    condicion |= ~Q(revisar_prioridad="")  # marcados por revisar (importación de licencias aprobadas, D45)
    return Tramite.objects.filter(eliminado=False).filter(condicion).count()


def carpetas_atrasadas(hoy=None):
    """Préstamos sin devolver que pasaron el plazo de «Plazos y alertas», los más atrasados primero."""
    hoy = hoy or date.today()
    limite = hoy - timedelta(days=ConfiguracionLicencias.actual().dias_prestamo)
    return list(PrestamoCarpeta.objects.filter(fecha_devolucion__isnull=True, fecha_prestamo__lt=limite)
                .select_related("aop", "registrado_por").order_by("fecha_prestamo", "id"))


def contador():
    """{vencidos, por_vencer, anuales, carpetas}: para la barra (en caché unos minutos)."""
    datos = cache.get(CLAVE_CACHE)
    if datos is None or "carpetas" not in datos:
        datos = guardar_contador(*plazos(), anuales_pendientes())
    return datos


def guardar_contador(vencidos, por_vencer, anuales, carpetas=None):
    carpetas = carpetas_atrasadas() if carpetas is None else carpetas
    datos = {"vencidos": len(vencidos), "por_vencer": len(por_vencer), "anuales": len(anuales), "carpetas": len(carpetas)}
    datos["total"] = datos["vencidos"] + datos["anuales"] + datos["carpetas"]
    cache.set(CLAVE_CACHE, datos, SEGUNDOS_CACHE)
    return datos


def invalidar(**_):
    cache.delete(CLAVE_CACHE)
