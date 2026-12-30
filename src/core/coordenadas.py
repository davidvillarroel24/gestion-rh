"""
Coordenadas en los tres formatos que llegan a la Secretaría (D47) y su conversión al punto WGS84 que usa el mapa:

- UTM WGS84 zona 19S o 20S (este, norte en metros). Cochabamba cruza las dos zonas (límite en el meridiano -66);
- latitud y longitud en grados decimales (-17.405864, -66.179261);
- latitud y longitud en grados, minutos y segundos (17°24'21.1" S, 66°10'45.3" O).

Y al revés, para fichas y reportes: de un punto a los tres formatos. El mismo criterio está en el visor
(static/visor/js/coordenadas.js).

En grados (decimales o GMS) sin signo ni hemisferio se asume Sur y Oeste, que es donde está todo el departamento.
"""

import re

from django.contrib.gis.geos import Point

LIMITE_ZONAS = -66.0   # al oeste, zona 19S; al este, zona 20S
SRID_ZONA = {19: 32719, 20: 32720}


class CoordenadaInvalida(ValueError):
    pass


def numero(texto):
    """«797.964,20» → 797964.2; «-17,4058» → -17.4058. None si no hay número."""
    if isinstance(texto, (int, float)):
        return float(texto)
    t = str(texto or "").strip().replace(" ", "")
    m = re.search(r"-?\d[\d.,]*", t)
    if not m:
        return None
    t = m.group(0)
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif t.count(",") == 1:
        t = t.replace(",", ".")
    elif t.count(".") > 1 or t.count(",") > 1:
        t = t.replace(".", "").replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


# ---------------------------------------------------------------- grados

def _rango(valor, eje):
    limite = 90 if eje == "lat" else 180
    if abs(valor) > limite:
        raise CoordenadaInvalida(f"{'Latitud' if eje == 'lat' else 'Longitud'} fuera de rango (±{limite}).")
    return valor


def decimal(texto, eje):
    """Grados decimales; sin signo se asume Sur/Oeste (negativo)."""
    valor = numero(texto)
    if valor is None:
        raise CoordenadaInvalida(f"Escriba la {'latitud' if eje == 'lat' else 'longitud'} en grados decimales.")
    texto = str(texto).upper()
    if "-" not in texto and not re.search(r"[NE]\s*$", texto):
        valor = -abs(valor)
    return _rango(valor, eje)


def gms(texto, eje):
    """Grados, minutos y segundos → grados decimales.

    Acepta 17°24'21.1"S, 17 24 21,1 S, -17°24'21", 17°24.35' S, 66º10'45" O (o W). Sin signo ni letra: Sur/Oeste."""
    t = str(texto or "").upper().replace("’", "'").replace("´", "'").replace("”", '"').replace("''", '"')
    letra = re.search(r"[NSEWO]", t)
    partes = re.findall(r"\d+(?:[.,]\d+)?", t)
    if not partes or len(partes) > 3:
        raise CoordenadaInvalida(f"Escriba la {'latitud' if eje == 'lat' else 'longitud'} como grados, minutos y segundos "
                                 "(ej. 17°24'21.1\").")
    g, m, s = (float(p.replace(",", ".")) for p in partes + ["0"] * (3 - len(partes)))
    if m >= 60 or s >= 60:
        raise CoordenadaInvalida("Los minutos y los segundos deben ser menores que 60.")
    valor = g + m / 60 + s / 3600
    if letra:
        if (eje == "lat" and letra.group(0) not in "NS") or (eje == "lon" and letra.group(0) not in "EWO"):
            raise CoordenadaInvalida(f"Hemisferio «{letra.group(0)}» no corresponde a la "
                                     f"{'latitud' if eje == 'lat' else 'longitud'}.")
        negativo = letra.group(0) in "SWO"
    else:
        negativo = True   # sin letra ni signo: Sur / Oeste (o con «-», también negativo)
    return _rango(-valor if negativo else valor, eje)


def a_gms(valor, eje, decimales=1):
    """-17.405864, "lat" → 17°24'21.1" S."""
    hemisferio = ("S" if valor < 0 else "N") if eje == "lat" else ("O" if valor < 0 else "E")
    resto = abs(valor)
    g = int(resto)
    m = int((resto - g) * 60)
    s = round(((resto - g) * 60 - m) * 60, decimales)
    if s >= 60:
        s, m = 0.0, m + 1
    if m >= 60:
        m, g = 0, g + 1
    return f"{g}°{m:02d}'{s:0{3 + decimales}.{decimales}f}\" {hemisferio}"


# ---------------------------------------------------------------- UTM

def zona_de(lon):
    return 19 if lon < LIMITE_ZONAS else 20


def desde_utm(este, norte, zona):
    """Punto WGS84 desde UTM de la zona indicada (19 o 20, hemisferio sur)."""
    e, n = numero(este), numero(norte)
    if e is None or n is None:
        raise CoordenadaInvalida("Escriba el este y el norte UTM en metros.")
    if not (100_000 <= e <= 900_000) or not (7_000_000 <= n <= 10_000_000):
        raise CoordenadaInvalida("Este (100 000–900 000 m) o norte (7 000 000–10 000 000 m) fuera de rango para UTM sur.")
    p = Point(e, n, srid=SRID_ZONA[int(zona)])
    p.transform(4326)
    return p


def a_utm(punto):
    """(zona, este, norte) en la zona que corresponde a su longitud."""
    zona = zona_de(punto.x)
    p = punto.transform(SRID_ZONA[zona], clone=True)
    return zona, p.x, p.y


def formatos(punto):
    """Los tres formatos de un punto, para mostrar o exportar."""
    if punto is None:
        return None
    zona, este, norte = a_utm(punto)
    return {"lat": round(punto.y, 6), "lon": round(punto.x, 6),
            "lat_gms": a_gms(punto.y, "lat"), "lon_gms": a_gms(punto.x, "lon"),
            "zona": f"{zona}S", "este": round(este, 2), "norte": round(norte, 2)}


COLUMNAS_EXCEL = ["Latitud", "Longitud", "Latitud (GMS)", "Longitud (GMS)", "Zona UTM", "Este (m)", "Norte (m)"]


def columnas_excel(punto):
    f = formatos(punto)
    if f is None:
        return [None] * len(COLUMNAS_EXCEL)
    return [f["lat"], f["lon"], f["lat_gms"], f["lon_gms"], f["zona"], f["este"], f["norte"]]
