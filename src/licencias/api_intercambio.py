"""Endpoints de prueba para identidad, políticas y validación del intercambio."""

import json
from uuid import UUID

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.alcance import ve_licencias

from .models import PerfilIntercambioLicencias
from .paquetes import PaqueteInvalido, validar_paquete
from .permisos_intercambio import columnas_escritura, columnas_lectura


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
    operacion = documento.get("operacion")
    operaciones = {clave for clave, _ in PerfilIntercambioLicencias.OPERACIONES}
    if operacion not in operaciones:
        return JsonResponse({"error": "La operación no es válida."}, status=400)
    lectura = columnas_lectura(request.user, identidad_local["sede"], operacion)
    escritura = columnas_escritura(request.user, identidad_local["sede"], operacion)
    try:
        paquete = validar_paquete(documento, instancia_destino=identidad_local["instancia_id"],
                                  sede_destino=identidad_local["sede"],
                                  columnas_lectura=lectura, columnas_escritura=escritura)
    except PaqueteInvalido as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"valido": True, "paquete_id": paquete["paquete_id"],
                         "operacion": paquete["operacion"], "registros": len(paquete["registros"]),
                         "escritura_habilitada": False,
                         "detalle": "Validación correcta; esta API de prueba todavía no modifica trámites."})
