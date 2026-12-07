"""Almacenamiento de archivos estáticos (collectstatic).

Igual que el de WhiteNoise, pero sin seguir los comentarios ``sourceMappingURL``. Las
bibliotecas de static/vendor traen ese comentario y no traen el .map (no hace falta en
producción y esos archivos no se editan, ver vendor/LEEME.md). Django intenta reescribir
esa referencia, no encuentra el archivo y collectstatic se detiene.
"""

from whitenoise.storage import CompressedManifestStaticFilesStorage


def _sin_mapas(patrones):
    def es_mapa(p):
        return "sourceMappingURL" in (p[0] if isinstance(p, tuple) else p)

    return tuple((ext, tuple(p for p in lista if not es_mapa(p))) for ext, lista in patrones)


class Estaticos(CompressedManifestStaticFilesStorage):
    patterns = _sin_mapas(CompressedManifestStaticFilesStorage.patterns)
