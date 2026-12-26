"""Endpoints de prueba para identidad, políticas y validación del intercambio."""

import json
from uuid import UUID

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.alcance import ve_licencias

from .models import COLUMNAS, EventoIntercambioLicencias, PerfilIntercambioLicencias, Tramite
from .paquetes import PaqueteInvalido, crear_paquete, validar_paquete
from .cifrado import (ClaveNoConfigurada, ErrorCifrado, cifrar_paquete, descifrar_paquete,
                      huella_clave_publica, informacion_clave_publica)
from .permisos_intercambio import columnas_escritura, columnas_lectura, operacion_autorizada
from .tabla import Contexto, valor
from .recepcion import aplicar_paquete

TAMANO_PAGINA_MAXIMO = 100
TAMANO_ENVELOPE_MAXIMO = 3 * 1024 * 1024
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


def _validar_documento(request, identidad_local, documento):
    if not isinstance(documento, dict) or not isinstance(documento.get("eventos"), list) or not documento["eventos"]:
        return None, JsonResponse({"error": "El paquete debe contener una lista no vacía de eventos."}, status=400)
    acciones = {evento.get("tipo") for evento in documento["eventos"] if isinstance(evento, dict)}
    if not acciones or acciones - {"CREADO", "EDITADO"} or len(acciones) != len(documento["eventos"]):
        return None, JsonResponse({"error": "El tipo de evento no es válido."}, status=400)
    operacion_por_accion = {"CREADO": "CREAR", "EDITADO": "EDITAR"}
    permisos = {}
    for accion in acciones:
        operacion = operacion_por_accion[accion]
        if not operacion_autorizada(request.user, identidad_local["sede"], operacion):
            return None, JsonResponse({"error": f"No hay un perfil activo para {operacion.lower()}."}, status=403)
        permisos[accion] = columnas_escritura(request.user, identidad_local["sede"], operacion)
    try:
        paquete = validar_paquete(documento, instancia_destino=identidad_local["instancia_id"],
                                  sede_destino=identidad_local["sede"], permisos_por_accion=permisos)
    except PaqueteInvalido as error:
        return None, JsonResponse({"error": str(error)}, status=400)
    return paquete, None


def _leer_json(request):
    try:
        if len(request.body) > TAMANO_ENVELOPE_MAXIMO:
            return None, JsonResponse({"error": "El archivo supera el tamaño máximo permitido."}, status=413)
        return json.loads(request.body), None
    except RequestDataTooBig:
        return None, JsonResponse({"error": "El archivo supera el tamaño máximo permitido."}, status=413)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({"error": "El cuerpo debe ser un documento JSON válido."}, status=400)


@require_GET
def identidad(request):
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    try:
        clave = informacion_clave_publica()
    except ClaveNoConfigurada:
        clave = None
    except ErrorCifrado:
        return JsonResponse({"error": "La clave de intercambio de esta instalación no es válida."}, status=503)
    return JsonResponse({"instalacion": identidad_local, "api": "licencias-intercambio-v1",
                         "cifrado": {"disponible": clave is not None, "clave_publica": clave}})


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
    documento, error = _leer_json(request)
    if error:
        return error
    paquete, error = _validar_documento(request, identidad_local, documento)
    if error:
        return error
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
    documento, error = _leer_json(request)
    if error:
        return error
    paquete, error = _validar_documento(request, identidad_local, documento)
    if error:
        return error
    resultado, repetido = aplicar_paquete(paquete, usuario=request.user)
    return JsonResponse({"valido": True, "repetido": repetido, **resultado})


@require_POST
def aplicar_paquete_cifrado_api(request):
    """Descifra un archivo dirigido a esta sede y procesa sus eventos autorizados."""
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    envelope, error = _leer_json(request)
    if error:
        return error
    try:
        documento = descifrar_paquete(envelope, instancia_destino=identidad_local["instancia_id"],
                                      sede_destino=identidad_local["sede"])
    except ClaveNoConfigurada:
        return JsonResponse({"error": "El servidor aún no tiene una clave privada de intercambio."}, status=503)
    except ErrorCifrado as error:
        return JsonResponse({"error": str(error)}, status=400)
    paquete, error = _validar_documento(request, identidad_local, documento)
    if error:
        return error
    resultado, repetido = aplicar_paquete(paquete, usuario=request.user)
    return JsonResponse({"valido": True, "repetido": repetido, **resultado})


@require_POST
def exportar_paquete_cifrado_api(request):
    """Empaqueta hasta 100 eventos locales autorizados y descarga el envelope cifrado."""
    no_auth = _no_autenticado(request)
    if no_auth:
        return no_auth
    sin_acceso = _sin_acceso_licencias(request)
    if sin_acceso:
        return sin_acceso
    identidad_local = _identidad()
    if identidad_local is None:
        return JsonResponse({"error": "La identidad de esta instalación no está configurada."}, status=503)
    solicitud, error = _leer_json(request)
    if error:
        return error
    destino = solicitud.get("destino") if isinstance(solicitud, dict) else None
    if (not isinstance(destino, dict) or not isinstance(destino.get("clave_publica"), str)
            or not isinstance(destino.get("huella_sha256"), str)):
        return JsonResponse({"error": "Indica la instalación destino, su clave pública y su huella SHA-256."}, status=400)
    clave_publica = destino["clave_publica"]
    if len(clave_publica) > 8192:
        return JsonResponse({"error": "La clave pública supera el tamaño permitido."}, status=400)
    try:
        huella_real = huella_clave_publica(clave_publica)
    except ErrorCifrado as error:
        return JsonResponse({"error": str(error)}, status=400)
    if huella_real != destino["huella_sha256"].lower():
        return JsonResponse({"error": "La huella no coincide con la clave pública indicada. Revisa los datos del destino."}, status=400)

    try:
        desde_evento_id = int(solicitud.get("desde_evento_id", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "El cursor de eventos debe ser un entero."}, status=400)
    if desde_evento_id < 0:
        return JsonResponse({"error": "El cursor de eventos no puede ser negativo."}, status=400)
    eventos_locales = list(EventoIntercambioLicencias.objects.filter(
        instancia_origen=identidad_local["instancia_id"], sede_origen=identidad_local["sede"],
        id__gt=desde_evento_id,
    ).order_by("id")[:100])
    eventos = []
    permisos_por_accion = {}
    for evento in eventos_locales:
        operacion = {"CREADO": "CREAR", "EDITADO": "EDITAR"}.get(evento.tipo)
        if not operacion or not operacion_autorizada(request.user, identidad_local["sede"], operacion):
            continue
        permiso = columnas_escritura(request.user, identidad_local["sede"], operacion)
        campos = evento.despues or {}
        if not set(campos).intersection(permiso):
            continue
        permisos_por_accion[evento.tipo] = permiso
        eventos.append({
            "evento_id": str(evento.evento_id),
            "registro_id": str(evento.registro_id),
            "tipo": evento.tipo,
            "ocurrido_en": evento.ocurrido_en.isoformat(),
            "antes": evento.antes,
            "despues": evento.despues,
        })
    if not eventos:
        return JsonResponse({"error": "No hay eventos de salida autorizados para exportar."}, status=400)
    try:
        paquete = crear_paquete(
            instancia_origen=identidad_local["instancia_id"], sede_origen=identidad_local["sede"],
            instancia_destino=destino.get("instancia_id"), sede_destino=destino.get("sede"),
            permisos_por_accion=permisos_por_accion, eventos=eventos,
        )
        envelope = cifrar_paquete(paquete, clave_publica)
    except (PaqueteInvalido, ErrorCifrado) as error:
        return JsonResponse({"error": str(error)}, status=400)

    contenido = json.dumps(envelope, ensure_ascii=False, separators=(",", ":"))
    respuesta = HttpResponse(contenido, content_type="application/vnd.sdmayrh.licencias-cifrado+json")
    respuesta["Content-Disposition"] = f'attachment; filename="licencias-{identidad_local["sede"].lower()}-{paquete["paquete_id"]}.sdlic"'
    respuesta["Cache-Control"] = "no-store"
    respuesta["X-Proximo-Evento-Id"] = str(eventos_locales[-1].id)
    return respuesta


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
