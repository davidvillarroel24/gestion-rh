"""Captura estados portables de trámites para el intercambio entre sedes."""

from contextlib import contextmanager
from datetime import date, datetime
from uuid import UUID

from django.conf import settings
from django.db import transaction

from .models import COLUMNAS_ESCRITURA, EventoIntercambioLicencias, Tramite


def _nombre(obj):
    return obj.nombre if obj else None


def instantanea_tramite(tramite):
    """Representación JSON sin PK locales para los campos de intercambio."""
    aop = tramite.aop
    valores = {
        "numero": tramite.numero,
        "numero_asignado": tramite.numero_asignado,
        "fecha_presentacion": tramite.fecha_presentacion,
        "aop": _nombre(aop),
        "municipios": sorted(aop.municipios.values_list("nombre", flat=True)),
        "tipo_documento": _nombre(tramite.tipo_documento),
        "gestion_documento": tramite.gestion_documento,
        "representante": _nombre(aop.representante),
        "consultor": _nombre(aop.consultor),
        "telefono": (aop.consultor or aop.representante).telefono if (aop.consultor or aop.representante) else "",
        "correo": aop.representante.correo if aop.representante else "",
        "tipo_ingreso": _nombre(tramite.tipo_ingreso),
        "tecnico": tramite.tecnico,
        "legal": tramite.legal,
        "categoria": _nombre(tramite.categoria),
        "fecha_resultado": tramite.fecha_resultado,
        "entregado": tramite.entregado,
        "fecha_recepcion": tramite.fecha_recepcion,
        "nro_recepcion": tramite.nro_recepcion,
        "observaciones": tramite.observaciones,
        "proyecto": tramite.proyecto.codigo if tramite.proyecto else None,
    }
    resultado = {}
    for campo in COLUMNAS_ESCRITURA:
        valor = valores[campo]
        if isinstance(valor, (date, datetime)):
            valor = valor.isoformat()
        resultado[campo] = valor
    return resultado


def _origen():
    try:
        instancia = UUID(settings.LICENCIAS_INSTANCIA_ID)
    except (ValueError, TypeError, AttributeError):
        instancia = None
    sede = getattr(settings, "LICENCIAS_SEDE", "")
    if sede not in {clave for clave, _ in EventoIntercambioLicencias._meta.get_field("sede_origen").choices}:
        sede = ""
    return instancia, sede


def registrar_evento_tramite(tramite, *, anterior, actor=None, using="default"):
    """Registra alta o solo los campos realmente modificados; la fila y evento son atómicos."""
    despues_completo = instantanea_tramite(tramite)
    if anterior is None:
        tipo, antes, despues = "CREADO", None, despues_completo
    else:
        cambiados = [campo for campo in despues_completo if anterior.get(campo) != despues_completo[campo]]
        if not cambiados:
            return None
        tipo = "EDITADO"
        antes = {campo: anterior[campo] for campo in cambiados}
        despues = {campo: despues_completo[campo] for campo in cambiados}
    instancia, sede = _origen()
    if actor is None and tipo == "CREADO":
        actor = tramite.registrado_por
    return EventoIntercambioLicencias.objects.using(using).create(
        tramite=tramite,
        registro_id=tramite.intercambio_id,
        tipo=tipo,
        antes=antes,
        despues=despues,
        instancia_origen=instancia,
        sede_origen=sede,
        actor=actor,
    )


@contextmanager
def registrar_cambios(ids, actor):
    """Anota los cambios de los trámites `ids` que no pasan por `Tramite.save()` (ficha de la AOP, revisión)."""
    with transaction.atomic():
        tramites = Tramite.objects.filter(pk__in=list(ids), eliminado=False).select_related(
            "aop__representante", "aop__consultor", "tipo_documento", "tipo_ingreso", "categoria", "proyecto")
        anteriores = {t.pk: instantanea_tramite(t) for t in tramites}
        yield
        for t in tramites.all():  # `.all()` vuelve a consultar la base
            registrar_evento_tramite(t, anterior=anteriores[t.pk], actor=actor)
