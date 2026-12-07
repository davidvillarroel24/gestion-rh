"""
Validación de archivos subidos: extensión permitida, tamaño y que el contenido corresponda a la extensión
(un .pdf que en realidad es un ejecutable se rechaza). No reemplaza a un antivirus: ver docs de despliegue.
"""

from django.core.exceptions import ValidationError

TAMANO_MAXIMO_DOCUMENTO = 25 * 1024 * 1024

# extensión -> comienzos válidos del archivo (None = texto: sin bytes nulos)
FIRMAS = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "docx": (b"PK\x03\x04",),
    "xlsx": (b"PK\x03\x04",),
    "xlsm": (b"PK\x03\x04",),
    "pptx": (b"PK\x03\x04",),
    "zip": (b"PK\x03\x04",),
    "kmz": (b"PK\x03\x04",),
    "doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "xls": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "csv": None, "txt": None, "kml": None, "geojson": None, "json": None,
}
DOCUMENTOS = ("pdf", "png", "jpg", "jpeg", "docx", "xlsx", "doc", "xls", "pptx", "csv", "txt", "kml", "kmz", "geojson", "zip")
CARGAS = ("xlsx", "xlsm", "csv", "kml", "kmz", "geojson", "json", "zip")


def extension(nombre):
    return nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""


def validar_contenido(archivo, permitidas):
    """Lanza ValidationError si la extensión no está permitida o el contenido no es de ese tipo."""
    ext = extension(archivo.name)
    if ext not in permitidas:
        raise ValidationError(f"Tipo de archivo no permitido (.{ext or '?'}). Permitidos: {', '.join('.' + e for e in permitidas)}.")
    posicion = archivo.tell() if hasattr(archivo, "tell") else 0
    archivo.seek(0)
    cabecera = archivo.read(4096)
    archivo.seek(posicion)
    firmas = FIRMAS[ext]
    if firmas is None:
        if b"\x00" in cabecera:
            raise ValidationError(f"El archivo no parece un .{ext} válido (contiene datos binarios).")
    elif not cabecera.startswith(firmas):
        raise ValidationError(f"El contenido del archivo no corresponde a su extensión (.{ext}).")


def validar_documento(archivo):
    """Validador del campo Documento.archivo."""
    if archivo.size > TAMANO_MAXIMO_DOCUMENTO:
        raise ValidationError("El documento no puede pasar de 25 MB.")
    validar_contenido(archivo, DOCUMENTOS)
