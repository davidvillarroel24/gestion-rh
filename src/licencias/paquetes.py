"""Contrato de eventos bidireccionales para el intercambio de Licencias.

Los PK enteros de Django son locales. Cada evento identifica el trámite por su
UUID global y expresa el cambio como estado anterior/nuevo, de modo que pueda
viajar en cualquier sentido sin sobrescribir una edición concurrente.
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from .models import COLUMNAS, COLUMNAS_ESCRITURA, PerfilIntercambioLicencias

FORMATO = "sdmayrh.licencias"
VERSION = 2
SEDES = {clave for clave, _ in PerfilIntercambioLicencias.SEDES}
ACCIONES = {"CREADO": "CREAR", "EDITADO": "EDITAR"}
COLUMNAS_ESQUEMA = [clave for clave, _ in COLUMNAS]


class PaqueteInvalido(ValueError):
    """El documento no cumple el contrato o contiene datos no autorizados."""


def _uuid(valor, nombre):
    try:
        return str(UUID(str(valor)))
    except (ValueError, TypeError, AttributeError) as error:
        raise PaqueteInvalido(f"{nombre} debe ser un UUID válido.") from error


def _fecha_hora(valor, nombre):
    if not isinstance(valor, str):
        raise PaqueteInvalido(f"{nombre} debe ser una fecha y hora ISO 8601.")
    try:
        resultado = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as error:
        raise PaqueteInvalido(f"{nombre} debe ser una fecha y hora ISO 8601.") from error
    if resultado.tzinfo is None:
        raise PaqueteInvalido(f"{nombre} debe incluir zona horaria.")
    return resultado.astimezone(timezone.utc).isoformat()


def _campos(valor, nombre):
    if not isinstance(valor, dict) or not all(isinstance(k, str) for k in valor):
        raise PaqueteInvalido(f"{nombre} debe ser un objeto de campos.")
    desconocidas = set(valor) - set(COLUMNAS_ESQUEMA)
    if desconocidas:
        raise PaqueteInvalido(f"{nombre} contiene columnas desconocidas: {', '.join(sorted(desconocidas))}.")
    return valor


def crear_paquete(*, instancia_origen, sede_origen, instancia_destino, sede_destino,
                  permisos_por_accion, eventos):
    """Crea un paquete con eventos `CREADO`/`EDITADO`, filtrando por política local."""
    if sede_origen not in SEDES or sede_destino not in SEDES:
        raise PaqueteInvalido("La sede de origen o destino no es válida.")
    if sede_origen == sede_destino:
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")
    origen_id = _uuid(instancia_origen, "instancia_origen")
    destino_id = _uuid(instancia_destino, "instancia_destino")
    if origen_id == destino_id:
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")
    if not isinstance(permisos_por_accion, dict) or not isinstance(eventos, list):
        raise PaqueteInvalido("Los permisos y eventos del paquete no son válidos.")
    if not eventos:
        raise PaqueteInvalido("El paquete debe contener al menos un evento.")

    permisos = {}
    for accion in ACCIONES:
        declaradas = permisos_por_accion.get(accion, set())
        if not isinstance(declaradas, (set, list, tuple)):
            raise PaqueteInvalido(f"El perfil de {accion} no contiene una lista de columnas.")
        columnas = set(declaradas)
        if columnas - set(COLUMNAS_ESQUEMA):
            raise PaqueteInvalido(f"El perfil de {accion} contiene columnas desconocidas.")
        if columnas - COLUMNAS_ESCRITURA:
            raise PaqueteInvalido(f"El perfil de {accion} contiene columnas de solo lectura o calculadas.")
        permisos[accion] = columnas

    ids_vistos = set()
    eventos_seguros = []
    columnas_incluidas = set()
    for indice, evento in enumerate(eventos, start=1):
        nombre = f"eventos[{indice}]"
        if not isinstance(evento, dict):
            raise PaqueteInvalido(f"{nombre} no es válido.")
        accion = evento.get("tipo")
        if not isinstance(accion, str) or accion not in ACCIONES:
            raise PaqueteInvalido(f"{nombre}.tipo debe ser CREADO o EDITADO.")
        evento_id = _uuid(evento.get("evento_id") or uuid4(), f"{nombre}.evento_id")
        if evento_id in ids_vistos:
            raise PaqueteInvalido(f"{nombre}.evento_id está repetido.")
        ids_vistos.add(evento_id)
        registro_id = _uuid(evento.get("registro_id"), f"{nombre}.registro_id")
        antes, despues = evento.get("antes"), evento.get("despues")
        if accion == "CREADO":
            if antes is not None:
                raise PaqueteInvalido(f"{nombre}: un evento CREADO debe tener antes=null.")
            despues = _campos(despues, f"{nombre}.despues")
            campos_antes = None
            campos_despues = {k: v for k, v in despues.items() if k in permisos[accion]}
        else:
            campos_antes = _campos(antes, f"{nombre}.antes")
            campos_despues = _campos(despues, f"{nombre}.despues")
            if set(campos_antes) != set(campos_despues):
                raise PaqueteInvalido(f"{nombre}: antes y despues deben incluir las mismas columnas.")
            campos_antes = {k: v for k, v in campos_antes.items() if k in permisos[accion]}
            campos_despues = {k: v for k, v in campos_despues.items() if k in permisos[accion]}
        columnas_incluidas.update(campos_despues)
        if campos_antes is not None:
            columnas_incluidas.update(campos_antes)
        eventos_seguros.append({
            "evento_id": evento_id,
            "registro_id": registro_id,
            "tipo": accion,
            "ocurrido_en": _fecha_hora(evento.get("ocurrido_en") or datetime.now(timezone.utc).isoformat(),
                                       f"{nombre}.ocurrido_en"),
            "antes": campos_antes,
            "despues": campos_despues,
        })

    return {
        "formato": FORMATO,
        "version": VERSION,
        "paquete_id": str(uuid4()),
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "origen": {"instancia_id": origen_id, "sede": sede_origen},
        "destino": {"instancia_id": destino_id, "sede": sede_destino},
        "columnas_esquema": COLUMNAS_ESQUEMA.copy(),
        "columnas_autorizadas": sorted(columnas_incluidas),
        "eventos": eventos_seguros,
    }


def validar_paquete(documento, *, instancia_destino, sede_destino, permisos_por_accion):
    """Valida el paquete completo contra identidad y políticas del receptor.

    No aplica eventos ni modifica la base. El importador deberá deduplicar por
    `evento_id` y comparar `antes` con el estado local antes de aplicar `despues`.
    """
    if not isinstance(documento, dict):
        raise PaqueteInvalido("El paquete debe ser un objeto JSON.")
    if documento.get("formato") != FORMATO or documento.get("version") != VERSION:
        raise PaqueteInvalido("El formato o la versión del paquete no son compatibles.")
    paquete_id = _uuid(documento.get("paquete_id"), "paquete_id")
    _fecha_hora(documento.get("creado_en"), "creado_en")
    origen, destino = documento.get("origen"), documento.get("destino")
    if not isinstance(origen, dict) or not isinstance(destino, dict):
        raise PaqueteInvalido("Faltan los datos de origen o destino.")
    origen_id = _uuid(origen.get("instancia_id"), "origen.instancia_id")
    destino_id = _uuid(destino.get("instancia_id"), "destino.instancia_id")
    if origen_id == destino_id:
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")
    if origen.get("sede") not in SEDES:
        raise PaqueteInvalido("La sede de origen no es válida.")
    if destino_id != _uuid(instancia_destino, "instancia_destino"):
        raise PaqueteInvalido("El paquete está dirigido a otra instalación.")
    if destino.get("sede") != sede_destino:
        raise PaqueteInvalido("El paquete está dirigido a otra sede.")
    if documento.get("columnas_esquema") != COLUMNAS_ESQUEMA:
        raise PaqueteInvalido("El esquema de columnas no coincide con esta versión.")
    anunciadas = documento.get("columnas_autorizadas")
    if (not isinstance(anunciadas, list) or not all(isinstance(campo, str) for campo in anunciadas)
            or len(anunciadas) != len(set(anunciadas)) or set(anunciadas) - set(COLUMNAS_ESQUEMA)):
        raise PaqueteInvalido("La lista de columnas autorizadas no es válida.")
    eventos = documento.get("eventos")
    if not isinstance(eventos, list):
        raise PaqueteInvalido("Los eventos deben enviarse como una lista.")
    if not eventos:
        raise PaqueteInvalido("El paquete debe contener al menos un evento.")
    if not isinstance(permisos_por_accion, dict):
        raise PaqueteInvalido("Las políticas del receptor no son válidas.")

    ids_vistos = set()
    columnas_incluidas = set()
    for indice, evento in enumerate(eventos, start=1):
        nombre = f"eventos[{indice}]"
        if not isinstance(evento, dict):
            raise PaqueteInvalido(f"{nombre} no es válido.")
        evento_id = _uuid(evento.get("evento_id"), f"{nombre}.evento_id")
        if evento_id in ids_vistos:
            raise PaqueteInvalido(f"{nombre}.evento_id está repetido.")
        ids_vistos.add(evento_id)
        _uuid(evento.get("registro_id"), f"{nombre}.registro_id")
        accion = evento.get("tipo")
        if not isinstance(accion, str) or accion not in ACCIONES:
            raise PaqueteInvalido(f"{nombre}.tipo debe ser CREADO o EDITADO.")
        if not isinstance(permisos_por_accion.get(accion), (set, list, tuple)):
            raise PaqueteInvalido(f"No hay política receptora para eventos {accion.lower()}.")
        permitidas = set(permisos_por_accion[accion])
        if permitidas - set(COLUMNAS_ESQUEMA):
            raise PaqueteInvalido("La política receptora contiene columnas desconocidas.")
        if permitidas - COLUMNAS_ESCRITURA:
            raise PaqueteInvalido("La política receptora incluye columnas calculadas o de sistema.")
        _fecha_hora(evento.get("ocurrido_en"), f"{nombre}.ocurrido_en")
        antes, despues = evento.get("antes"), evento.get("despues")
        if accion == "CREADO":
            if antes is not None:
                raise PaqueteInvalido(f"{nombre}: un evento CREADO debe tener antes=null.")
            despues = _campos(despues, f"{nombre}.despues")
            antes_campos = None
            despues_campos = despues
        else:
            antes_campos = _campos(antes, f"{nombre}.antes")
            despues_campos = _campos(despues, f"{nombre}.despues")
            if set(antes_campos) != set(despues_campos):
                raise PaqueteInvalido(f"{nombre}: antes y despues deben incluir las mismas columnas.")
        campos_evento = set(despues_campos) | (set(antes_campos) if antes_campos is not None else set())
        prohibidas = campos_evento - permitidas
        if prohibidas:
            raise PaqueteInvalido(f"{nombre} incluye columnas no autorizadas: {', '.join(sorted(prohibidas))}.")
        columnas_incluidas.update(campos_evento)

    if columnas_incluidas != set(anunciadas):
        raise PaqueteInvalido("La lista de columnas del paquete no coincide con sus eventos.")
    return {
        "paquete_id": paquete_id,
        "origen": {"instancia_id": origen_id, "sede": origen["sede"]},
        "destino": {"instancia_id": destino_id, "sede": destino["sede"]},
        "eventos": eventos,
    }
