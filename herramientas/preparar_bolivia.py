"""
Genera src/static/visor/datos/bolivia.geojson (silueta del país, simplificada)
a partir de planos/Bolivia/Bolivia_Silueta.geojson, para el mapa de ubicación
de la imagen exportada del visor.

Se corre una sola vez en la PC (el resultado se versiona; no forma parte de la
imagen Docker). Usa GEOS a través de Django, así que se corre desde src:

    cd src
    ../.venv/Scripts/python.exe ../herramientas/preparar_bolivia.py "D:/Gestion SDMAyRH/planos/Bolivia/Bolivia_Silueta.geojson"

Notas sobre el original: un solo MultiPolygon de ~49.000 vértices en CRS84. Sus
atributos («Región Hidrográfica 0») quedaron de la disolución de las cuencas y no
describen la geometría: se descartan.
"""

import json
import os
import sys
from pathlib import Path

TOLERANCIA = 0.01  # grados (~1 km): en un recuadro de ~200 px Bolivia mide ~0,07° por píxel
DECIMALES = 3


def main(origen):
    sys.path.insert(0, os.getcwd())
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    from django.contrib.gis.geos import GEOSGeometry, MultiPolygon

    datos = json.loads(Path(origen).read_text(encoding="utf-8"))
    partes = []
    for f in datos["features"]:
        g = GEOSGeometry(json.dumps(f["geometry"]), srid=4326)
        partes.extend(g if g.geom_type == "MultiPolygon" else [g])
    silueta = MultiPolygon(partes, srid=4326).unary_union.simplify(TOLERANCIA, preserve_topology=True)

    def redondear(c):
        return [redondear(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], DECIMALES), round(c[1], DECIMALES)]

    geometria = json.loads(silueta.geojson)
    geometria["coordinates"] = redondear(geometria["coordinates"])
    salida = Path(__file__).resolve().parent.parent / "src/static/visor/datos/bolivia.geojson"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"nombre": "Bolivia"}, "geometry": geometria}]}, separators=(",", ":")),
        encoding="utf-8")
    print(f"{salida} — {salida.stat().st_size / 1024:.0f} KB, {silueta.num_coords} vértices")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "D:/Gestion SDMAyRH/planos/Bolivia/Bolivia_Silueta.geojson")
