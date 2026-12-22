"""Endpoints de prueba para identidad, políticas y validación del intercambio."""

import json
from uuid import UUID

from django.conf import settings
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.alcance import ve_licencias

from .models import COLUMNAS, PerfilIntercambioLicencias, Tramite
from .paquetes import PaqueteInvalido, validar_paquete
from .permisos_intercambio import columnas_escritura, columnas_lectura, operacion_autorizada
from .tabla import Contexto, valor
from .recepcion import aplicar_paquete

TAMANO_PAGINA_MAXIMO = 100
BUSQUEDA = {
    "numero": "numero__icontains", "numero_asignado": "numero_asignado__icontains",
    "aop": "aop__nombre__icontains", "representante": "aop__representante__nombre__icontains",
    "consultor": "aop__consultor__nombre__icontains", "municipios": "aop__municipios__nombre__icontains",
    "tipo_documento": "tipo_documento__nombre__icontains", "tipo_ingreso": "tipo_ingreso__nombre__icontains",
    "categoria": "categoria__nombre__icontains", "tecnico": "tecnico__icontains",
    "legal": "legal__icontains", "observaciones": "observaciones__icontains",
}


def _identidad():
    """Devuelve identidad validada o None si la instalación no está configurada."""
    try:
        instancia = str(UUID(settings.LICENCIAS_INSTANCIA_ID))
    except (ValueError, TypeError, AttributeError):
        return None
    sede = settings.LICENCIAS_SEDE
    if sede not in {clave for clave, _ in PerfilIntercambioLicencias.SEDES}:
        return None
    return {"instancia_id": instancia, "sede": sede}


def _no_autenticado(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Autenticación requerida."}, status=401)
    return None


def _sin_acceso_licencias(request):
    if not ve_licencias(request.user):
        return JsonResponse({"error": "El usuario no tiene acceso a Licencias."}, status=403)
    return None


@require_GET
def identidad(request):
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    return JsonResponse({"instalacion": identidad_local, "api": "licencias-intercambio-v1"})


@require_GET
def perfil(request):
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    sede = identidad_local["sede"]
    operacion = request.GET.get("operacion", "")
    operaciones = {clave for clave, _ in PerfilIntercambioLicencias.OPERACIONES}
    if operacion not in operaciones:
        return JsonResponse({"error": "La operación solicitada no es válida."}, status=400)
    lectura = columnas_lectura(request.user, sede, operacion)
    escritura = columnas_escritura(request.user, sede, operacion)
    if not operacion_autorizada(request.user, sede, operacion):
        return JsonResponse({"error": "No hay un perfil activo para esta operación."}, status=403)
    return JsonResponse({"instalacion": identidad_local, "operacion": operacion,
                         "columnas_lectura": sorted(lectura), "columnas_escritura": sorted(escritura),
                         "autorizado": bool(lectura or escritura)})


@require_POST
def validar_paquete_api(request):
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    try:
        documento = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "El cuerpo debe ser un documento JSON válido."}, status=400)
    if not isinstance(documento, dict):
        return JsonResponse({"error": "El paquete debe ser un objeto JSON."}, status=400)
    eventos = documento.get("eventos")
    if not isinstance(eventos, list) or not eventos:
        return JsonResponse({"error": "Los eventos deben enviarse como una lista no vacía."}, status=400)
    acciones = set()
    for evento in eventos:
        tipo = evento.get("tipo") if isinstance(evento, dict) else None
        if not isinstance(tipo, str) or tipo not in {"CREADO", "EDITADO"}:
            return JsonResponse({"error": "El tipo de evento no es válido."}, status=400)
        acciones.add(tipo)
    operacion_por_accion = {"CREADO": "CREAR", "EDITADO": "EDITAR"}
    permisos = {}
    for accion in acciones:
        operacion = operacion_por_accion[accion]
        if not operacion_autorizada(request.user, identidad_local["sede"], operacion):
            return JsonResponse({"error": f"No hay un perfil activo para {operacion.lower()}."}, status=403)
        permisos[accion] = columnas_escritura(request.user, identidad_local["sede"], operacion)
    try:
        paquete = validar_paquete(documento, instancia_destino=identidad_local["instancia_id"],
                                  sede_destino=identidad_local["sede"],
                                  permisos_por_accion=permisos)
    except PaqueteInvalido as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"valido": True, "paquete_id": paquete["paquete_id"],
                         "eventos": len(paquete["eventos"]),
                         "escritura_habilitada": False,
                         "detalle": "Eventos válidos; esta API todavía no los aplica a trámites."})


@require_POST
def aplicar_paquete_api(request):
    """Valida y aplica eventos entrantes con deduplicación y control de conflicto."""
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    try:
        documento = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "El cuerpo debe ser un documento JSON válido."}, status=400)
    if not isinstance(documento, dict) or not isinstance(documento.get("eventos"), list) or not documento["eventos"]:
        return JsonResponse({"error": "El paquete debe contener una lista no vacía de eventos."}, status=400)
    acciones = {evento.get("tipo") for evento in documento["eventos"] if isinstance(evento, dict)}
    if not acciones or acciones - {"CREADO", "EDITADO"} or len(acciones) != len(documento["eventos"]):
        return JsonResponse({"error": "El tipo de evento no es válido."}, status=400)
    operacion_por_accion = {"CREADO": "CREAR", "EDITADO": "EDITAR"}
    permisos = {}
    for accion in acciones:
        operacion = operacion_por_accion[accion]
        if not operacion_autorizada(request.user, identidad_local["sede"], operacion):
            return JsonResponse({"error": f"No hay un perfil activo para {operacion.lower()}."}, status=403)
        permisos[accion] = columnas_escritura(request.user, identidad_local["sede"], operacion)
    try:
        paquete = validar_paquete(documento, instancia_destino=identidad_local["instancia_id"],
                                  sede_destino=identidad_local["sede"], permisos_por_accion=permisos)
    except PaqueteInvalido as error:
        return JsonResponse({"error": str(error)}, status=400)
    resultado, repetido = aplicar_paquete(paquete, usuario=request.user)
    return JsonResponse({"valido": True, "repetido": repetido, **resultado})


@require_GET
def consultar_tramites(request):
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    sede = identidad_local["sede"]
    if not operacion_autorizada(request.user, sede, "CONSULTAR"):
        return JsonResponse({"error": "No hay un perfil activo para consultar trámites."}, status=403)
    permitidas = columnas_lectura(request.user, sede, "CONSULTAR")
    try:
        offset = int(request.GET.get("desde", "0"))
        limite = int(request.GET.get("limite", "30"))
    except (TypeError, ValueError):
        return JsonResponse({"error": "desde y limite deben ser números enteros."}, status=400)
    if offset < 0 or not 1 <= limite <= TAMANO_PAGINA_MAXIMO:
        return JsonResponse({"error": f"desde no puede ser negativo y limite debe estar entre 1 y {TAMANO_PAGINA_MAXIMO}."}, status=400)

    qs = Tramite.objects.filter(eliminado=False).select_related(
        "aop__representante", "aop__consultor", "tipo_documento", "tipo_ingreso", "categoria",
        "proyecto", "registrado_por",
    ).prefetch_related("aop__municipios").order_by("-id")
    busqueda = request.GET.get("q", "").strip()
    if busqueda:
        expresiones = [Q(**{campo: busqueda}) for clave, campo in BUSQUEDA.items() if clave in permitidas]
        if not expresiones:
            return JsonResponse({"error": "El perfil no permite buscar por ningún campo."}, status=403)
        filtro = expresiones[0]
        for expresion in expresiones[1:]:
            filtro |= expresion
        qs = qs.filter(filtro).distinct()

    filas = list(qs[offset:offset + limite + 1])
    hay_mas = len(filas) > limite
    filas = filas[:limite]
    contexto = Contexto()
    contexto.marcar_superados(filas)
    registros = []
    for tramite in filas:
        registros.append({
            "registro_id": str(tramite.intercambio_id),
            "referencia_origen": {"instancia_id": identidad_local["instancia_id"],
                                  "entidad": "tramite", "id_local": tramite.pk},
            "campos": {campo: valor(tramite, campo, contexto) for campo in sorted(permitidas)},
        })
    return JsonResponse({
        "instalacion": identidad_local,
        "operacion": "CONSULTAR",
        "columnas_esquema": [clave for clave, _ in COLUMNAS],
        "columnas_autorizadas": sorted(permitidas),
        "desde": offset,
        "siguiente_desde": offset + len(filas) if hay_mas else None,
        "registros": registros,
    })
