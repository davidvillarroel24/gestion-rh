"""Cifrado de paquetes de intercambio para compartir por archivos."""

import base64
import binascii
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

FORMATO_CIFRADO = "sdmayrh.licencias-cifrado"
VERSION_CIFRADO = 1
ALGORITMO = "RSA-OAEP-3072-SHA256+A256GCM"
TAMANO_MAXIMO = 2 * 1024 * 1024
ETIQUETA_OAEP = b"sdmayrh.licencias-cifrado.v1"


class ErrorCifrado(ValueError):
    """El paquete está mal formado, alterado o no puede abrirse en esta sede."""


class ClaveNoConfigurada(ErrorCifrado):
    """No existe una clave privada configurada para esta instalación."""


def _clave_privada():
    ruta = str(getattr(settings, "LICENCIAS_CLAVE_PRIVADA", "") or "").strip()
    if not ruta:
        raise ClaveNoConfigurada("Falta configurar LICENCIAS_CLAVE_PRIVADA.")
    archivo = Path(ruta)
    if not archivo.is_file():
        raise ClaveNoConfigurada("No se encontró el archivo de clave privada configurado.")
    try:
        clave = serialization.load_pem_private_key(archivo.read_bytes(), password=None)
    except (OSError, ValueError, TypeError) as error:
        raise ClaveNoConfigurada("No se pudo cargar la clave privada de intercambio.") from error
    if not isinstance(clave, rsa.RSAPrivateKey) or clave.key_size < 3072:
        raise ClaveNoConfigurada("La clave privada debe ser RSA de 3072 bits o más.")
    return clave


def informacion_clave_publica():
    """Descriptor público que puede incluirse en la identidad/QR de esta sede."""
    clave_publica = _clave_privada().public_key()
    pem = clave_publica.public_bytes(serialization.Encoding.PEM,
                                     serialization.PublicFormat.SubjectPublicKeyInfo)
    der = clave_publica.public_bytes(serialization.Encoding.DER,
                                     serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"pem": pem.decode("ascii"), "huella_sha256": hashlib.sha256(der).hexdigest()}


def huella_clave_publica(clave_publica_pem):
    """Calcula la huella del formato DER normalizado de una clave RSA pÃºblica."""
    try:
        pem = clave_publica_pem.encode("ascii") if isinstance(clave_publica_pem, str) else clave_publica_pem
        clave = serialization.load_pem_public_key(pem)
    except (ValueError, TypeError, AttributeError) as error:
        raise ErrorCifrado("La clave pÃºblica del destino no es vÃ¡lida.") from error
    if not isinstance(clave, rsa.RSAPublicKey) or clave.key_size < 3072:
        raise ErrorCifrado("La clave pÃºblica del destino debe ser RSA de 3072 bits o mÃ¡s.")
    der = clave.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def _cabecera_aad(envelope):
    cabecera = {"formato": envelope["formato"], "version": envelope["version"],
                "algoritmo": envelope["algoritmo"], "destino": envelope["destino"]}
    return json.dumps(cabecera, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def cifrar_paquete(documento, clave_publica_pem):
    """Cifra el paquete lógico para la clave pública del servidor receptor."""
    if not isinstance(documento, dict) or not isinstance(documento.get("destino"), dict):
        raise ErrorCifrado("El paquete no contiene un destino válido.")
    destino = documento["destino"]
    if not isinstance(destino.get("instancia_id"), str) or not isinstance(destino.get("sede"), str):
        raise ErrorCifrado("El destino no contiene identidad y sede.")
    try:
        plaintext = json.dumps(documento, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as error:
        raise ErrorCifrado("El paquete contiene valores que no se pueden serializar.") from error
    if len(plaintext) > TAMANO_MAXIMO:
        raise ErrorCifrado("El paquete supera el tamaño permitido.")
    try:
        pem = clave_publica_pem.encode("ascii") if isinstance(clave_publica_pem, str) else clave_publica_pem
        clave_publica = serialization.load_pem_public_key(pem)
    except (ValueError, TypeError, AttributeError) as error:
        raise ErrorCifrado("La clave pública del destino no es válida.") from error
    if not isinstance(clave_publica, rsa.RSAPublicKey) or clave_publica.key_size < 3072:
        raise ErrorCifrado("La clave pública del destino debe ser RSA de 3072 bits o más.")

    envelope = {"formato": FORMATO_CIFRADO, "version": VERSION_CIFRADO, "algoritmo": ALGORITMO,
                "destino": {"instancia_id": destino["instancia_id"], "sede": destino["sede"]}}
    clave_datos = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    contenido = AESGCM(clave_datos).encrypt(nonce, plaintext, _cabecera_aad(envelope))
    clave_envuelta = clave_publica.encrypt(
        clave_datos,
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=ETIQUETA_OAEP),
    )
    return {**envelope,
            "clave_datos": base64.b64encode(clave_envuelta).decode("ascii"),
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "contenido": base64.b64encode(contenido).decode("ascii")}


def descifrar_paquete(envelope, *, instancia_destino, sede_destino):
    """Descifra y devuelve JSON; la API valida permisos y contrato después."""
    if not isinstance(envelope, dict):
        raise ErrorCifrado("El archivo cifrado debe contener un objeto JSON.")
    if (envelope.get("formato") != FORMATO_CIFRADO or envelope.get("version") != VERSION_CIFRADO
            or envelope.get("algoritmo") != ALGORITMO):
        raise ErrorCifrado("El formato de cifrado no es compatible.")
    destino = envelope.get("destino")
    if (not isinstance(destino, dict) or destino.get("instancia_id") != instancia_destino
            or destino.get("sede") != sede_destino):
        raise ErrorCifrado("El archivo está cifrado para otra instalación.")
    try:
        aad = _cabecera_aad(envelope)
        clave_envuelta = base64.b64decode(envelope["clave_datos"], validate=True)
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        contenido = base64.b64decode(envelope["contenido"], validate=True)
    except (KeyError, binascii.Error, ValueError, TypeError) as error:
        raise ErrorCifrado("El archivo cifrado está incompleto o mal formado.") from error
    if len(nonce) != 12 or len(contenido) > TAMANO_MAXIMO + 16:
        raise ErrorCifrado("El archivo cifrado supera el tamaño permitido o tiene un nonce inválido.")
    try:
        clave_datos = _clave_privada().decrypt(
            clave_envuelta,
            padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=ETIQUETA_OAEP),
        )
        plaintext = AESGCM(clave_datos).decrypt(nonce, contenido, aad)
        documento = json.loads(plaintext)
    except ClaveNoConfigurada:
        raise
    except (ValueError, TypeError, InvalidTag, json.JSONDecodeError) as error:
        raise ErrorCifrado("No se pudo descifrar el archivo; puede estar alterado o ser de otra instalación.") from error
    if not isinstance(documento, dict):
        raise ErrorCifrado("El contenido descifrado no es un paquete válido.")
    return documento
