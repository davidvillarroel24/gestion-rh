"""Contrato versionado para el intercambio de trámites de Licencias.

Este módulo define y valida el documento lógico que luego se cifra para el
destino. Nunca recibe ni devuelve bytes cifrados; el cifrado se integra en la
capa API/PWA y no cambia el contrato de datos.
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from .models import COLUMNAS, PerfilIntercambioLicencias

FORMATO = "sdmayrh.licencias"
VERSION = 1
SEDES = {clave for clave, _ in PerfilIntercambioLicencias.SEDES}
OPERACIONES = {clave for clave, _ in PerfilIntercambioLicencias.OPERACIONES}
COLUMNAS_ESQUEMA = [clave for clave, _ in COLUMNAS]


class PaqueteInvalido(ValueError):
    """El documento no cumple el contrato o contiene datos no autorizados."""


def _uuid(valor, nombre):
    try:
        return str(UUID(str(valor)))
    except (ValueError, TypeError, AttributeError) as error:
        raise PaqueteInvalido(f"{nombre} debe ser un UUID válido.") from error


def _referencia_origen(valor, nombre):
    """Referencia estable dentro de su instalación: instalación + tipo + PK local."""
    if not isinstance(valor, dict):
        raise PaqueteInvalido(f"{nombre} debe identificar una fila de origen.")
    instancia_id = _uuid(valor.get("instancia_id"), f"{nombre}.instancia_id")
    entidad = valor.get("entidad")
    if entidad != "tramite":
        raise PaqueteInvalido(f"{nombre}.entidad no es válida.")
    id_local = valor.get("id_local")
    if not isinstance(id_local, int) or isinstance(id_local, bool) or id_local < 1:
        raise PaqueteInvalido(f"{nombre}.id_local debe ser un entero positivo.")
    return instancia_id, entidad, id_local


def crear_paquete(*, instancia_origen, sede_origen, instancia_destino, sede_destino, operacion,
                  columnas_lectura, registros):
    """Construye el sobre estable; cada registro usa solo sus campos autorizados."""
    if sede_origen not in SEDES or sede_destino not in SEDES:
        raise PaqueteInvalido("La sede de origen o destino no es válida.")
    if sede_origen == sede_destino:
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")
    if operacion not in OPERACIONES:
        raise PaqueteInvalido("La operación no es válida.")
    if not isinstance(registros, list):
        raise PaqueteInvalido("Los registros deben enviarse como una lista.")
    columnas_permitidas = set(columnas_lectura)
    if columnas_permitidas - set(COLUMNAS_ESQUEMA):
        raise PaqueteInvalido("El perfil contiene columnas que no existen en el esquema.")

    origen_id = _uuid(instancia_origen, "instancia_origen")
    destino_id = _uuid(instancia_destino, "instancia_destino")
    if origen_id == destino_id:
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")
    instancia_referencia = destino_id if operacion == "SEGUIMIENTO" else origen_id
    registros_seguros = []
    campos_incluidos = set()
    referencias_vistas = set()
    for indice, registro in enumerate(registros, start=1):
        if not isinstance(registro, dict) or not isinstance(registro.get("campos"), dict):
            raise PaqueteInvalido(f"El registro {indice} no tiene un objeto de campos válido.")
        referencia = _referencia_origen(registro.get("referencia_origen"),
                                        f"registros[{indice}].referencia_origen")
        if referencia[0] != instancia_referencia:
            raise PaqueteInvalido(f"La referencia del registro {indice} no corresponde a la instalación del trámite.")
        if referencia in referencias_vistas:
            raise PaqueteInvalido(f"La referencia de origen se repite en el registro {indice}.")
        referencias_vistas.add(referencia)
        desconocidas = set(registro["campos"]) - set(COLUMNAS_ESQUEMA)
        if desconocidas:
            raise PaqueteInvalido(f"El registro {indice} contiene columnas desconocidas.")
        campos_seguros = {campo: valor for campo, valor in registro["campos"].items()
                          if campo in columnas_permitidas}
        campos_incluidos.update(campos_seguros)
        registros_seguros.append({
            "referencia_origen": {"instancia_id": referencia[0], "entidad": referencia[1], "id_local": referencia[2]},
            "campos": campos_seguros,
        })

    return {
        "formato": FORMATO,
        "version": VERSION,
        "paquete_id": str(uuid4()),
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "origen": {"instancia_id": origen_id, "sede": sede_origen},
        "destino": {"instancia_id": destino_id, "sede": sede_destino},
        "operacion": operacion,
        # Lista del esquema para identificar la versión de tabla. No implica que
        # se envíen valores de columnas que el perfil no autoriza.
        "columnas_esquema": COLUMNAS_ESQUEMA.copy(),
        "columnas_autorizadas": sorted(campos_incluidos),
        "registros": registros_seguros,
    }


def validar_paquete(documento, *, instancia_destino, sede_destino, columnas_lectura, columnas_escritura):
    """Valida el sobre y rechaza el paquete completo si trae campos no autorizados.

    La API debe llamar esta función después de descifrar y autenticar al usuario,
    y antes de escribir en la base de datos.
    """
    if not isinstance(documento, dict):
        raise PaqueteInvalido("El paquete debe ser un objeto JSON.")
    if documento.get("formato") != FORMATO or documento.get("version") != VERSION:
        raise PaqueteInvalido("El formato o la versión del paquete no son compatibles.")

    paquete_id = _uuid(documento.get("paquete_id"), "paquete_id")
    origen, destino = documento.get("origen"), documento.get("destino")
    if not isinstance(origen, dict) or not isinstance(destino, dict):
        raise PaqueteInvalido("Faltan los datos de origen o destino.")
    _uuid(origen.get("instancia_id"), "origen.instancia_id")
    if origen.get("sede") not in SEDES:
        raise PaqueteInvalido("La sede de origen no es válida.")
    if _uuid(destino.get("instancia_id"), "destino.instancia_id") != _uuid(instancia_destino, "instancia_destino"):
        raise PaqueteInvalido("El paquete está dirigido a otra instalación.")
    if destino.get("sede") != sede_destino:
        raise PaqueteInvalido("El paquete está dirigido a otra sede.")
    if _uuid(origen["instancia_id"], "origen.instancia_id") == _uuid(destino["instancia_id"], "destino.instancia_id"):
        raise PaqueteInvalido("El origen y el destino deben ser instalaciones distintas.")

    operacion = documento.get("operacion")
    if operacion not in OPERACIONES:
        raise PaqueteInvalido("La operación no es válida.")
    columnas = documento.get("columnas_esquema")
    if columnas != COLUMNAS_ESQUEMA:
        raise PaqueteInvalido("El esquema de columnas no coincide con esta versión.")
    anunciadas = documento.get("columnas_autorizadas")
    if (not isinstance(anunciadas, list) or not all(isinstance(campo, str) for campo in anunciadas)
            or len(anunciadas) != len(set(anunciadas))):
        raise PaqueteInvalido("La lista de columnas autorizadas no es válida.")
    if set(anunciadas) - set(COLUMNAS_ESQUEMA):
        raise PaqueteInvalido("El paquete declara columnas que no existen en el esquema.")
    registros = documento.get("registros")
    if not isinstance(registros, list):
        raise PaqueteInvalido("Los registros deben enviarse como una lista.")

    autorizadas = set(columnas_lectura if operacion == "CONSULTAR" else columnas_escritura)
    origen_id = str(UUID(str(origen["instancia_id"])))
    destino_id = str(UUID(str(destino["instancia_id"])))
    instancia_referencia = destino_id if operacion == "SEGUIMIENTO" else origen_id
    vistos = set()
    campos_incluidos = set()
    for indice, registro in enumerate(registros, start=1):
        if not isinstance(registro, dict):
            raise PaqueteInvalido(f"El registro {indice} no es válido.")
        referencia = _referencia_origen(registro.get("referencia_origen"),
                                        f"registros[{indice}].referencia_origen")
        if referencia[0] != instancia_referencia:
            raise PaqueteInvalido(f"La referencia del registro {indice} no corresponde a la instalación del trámite.")
        if referencia in vistos:
            raise PaqueteInvalido(f"La referencia de origen se repite en el registro {indice}.")
        vistos.add(referencia)
        campos = registro.get("campos")
        if not isinstance(campos, dict):
            raise PaqueteInvalido(f"Los campos del registro {indice} no son válidos.")
        prohibidos = set(campos) - autorizadas
        if prohibidos:
            raise PaqueteInvalido(f"El registro {indice} incluye columnas no autorizadas: "
                                  f"{', '.join(sorted(prohibidos))}.")
        if set(campos) - set(COLUMNAS_ESQUEMA):
            raise PaqueteInvalido(f"El registro {indice} incluye columnas desconocidas.")
        campos_incluidos.update(campos)

    if set(anunciadas) != campos_incluidos:
        raise PaqueteInvalido("La lista de columnas del paquete no coincide con los datos enviados.")

    return {
        "paquete_id": paquete_id,
        "origen": {"instancia_id": str(UUID(str(origen["instancia_id"]))), "sede": origen["sede"]},
        "destino": {"instancia_id": str(UUID(str(destino["instancia_id"]))), "sede": destino["sede"]},
        "operacion": operacion,
        "registros": registros,
    }
