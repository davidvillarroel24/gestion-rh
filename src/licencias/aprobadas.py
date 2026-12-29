"""
Importación de licencias aprobadas (D45): planilla «LICENCIAS APROBADAS GESTION 2026 - UCyFA.xlsx» y las de
los años siguientes con las mismas columnas.

Por cada licencia:
- busca la AOP (nombre igual; si no, por el número FNCA/MA del código de licencia y un nombre parecido);
- busca el trámite de esa AOP con ese número; lo completa o crea uno;
- ubica la AOP con la coordenada UTM (zona 19S o 20S según dónde cae) y controla que caiga en su municipio;
- completa el sector, el municipio y el representante de la AOP si estaban vacíos.

Nada se adivina en silencio: todo lo dudoso se importa igual y queda «por revisar» con prioridad
Alta (la AOP), Media (la ubicación o un dato distinto del que ya había) o Baja (vínculos por número, sin coordenadas).
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher

from django.contrib.contenttypes.models import ContentType
from django.contrib.gis.geos import Point
from django.db import transaction
from django.utils import timezone
from openpyxl import load_workbook

from core.texto import normalizar
from importador.models import Cambio, Importacion
from territorio.models import Municipio

from .carga import Registro, _persona, _version
from .models import (AOP, ORDEN_PRIORIDAD, Categoria, Equivalencia, Sector, TipoDocumentoAmbiental, TipoIngreso,
                     Tramite)

HOJA = "Expedientes"
# Encabezado normalizado -> campo. Se reconocen por nombre, no por posición.
COLUMNAS = {
    "tipo de licencia": "tipo_licencia", "aop": "aop", "representante legal": "representante", "municipio": "municipio",
    "sector": "sector", "longitud": "este", "latitud": "norte", "tipo de instrumento tramite": "instrumento",
    "codigo de licencia": "codigo", "fecha de emision": "fecha", "estado": "estado", "proximo paso": "proximo",
    "fuente respaldo": "fuente",
}
OBLIGATORIAS = {"aop", "codigo"}
MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                     "septiembre", "octubre", "noviembre", "diciembre"], start=1)}
MESES["setiembre"] = 9
NUMERO = re.compile(r"(?<![A-Za-z])(FNCA|MA|EMAP|CEMA|CROA)\D{0,4}?(\d{2,5})", re.I)
PARECIDO_MINIMO = 0.6
DIAS_MISMO_TRAMITE = 365   # un trámite del sistema con ese número pero más antiguo que esto es otro trámite (renovación)
DIAS_FECHA_DISTINTA = 60   # la fecha del resultado y la de emisión suelen diferir unos días: solo se avisa pasado esto
ALTA, MEDIA, BAJA = "alta", "media", "baja"


class PlanillaInvalida(Exception):
    pass


@dataclass
class Licencia:
    fila: int
    texto: dict
    aop: AOP | None = None
    aop_nombre: str = ""
    aop_nueva: bool = False
    tramite: Tramite | None = None
    numero: tuple | None = None          # ("FNCA", "3105")
    categoria: str = ""
    actualizada: bool = False
    fecha: date | None = None
    codigo: str = ""
    punto: Point | None = None
    municipio: Municipio | None = None
    sector: str = ""
    revisar: list = field(default_factory=list)   # [(prioridad, motivo)]
    duplicada: bool = False

    def marcar(self, prioridad, motivo):
        self.revisar.append((prioridad, motivo))

    @property
    def prioridad(self):
        return min((p for p, _ in self.revisar), key=ORDEN_PRIORIDAD.get, default="")

    @property
    def motivos(self):
        return " · ".join(m for _, m in sorted(self.revisar, key=lambda r: ORDEN_PRIORIDAD[r[0]]))

    @property
    def accion(self):
        if self.duplicada:
            return "Repetida en la planilla: se omite"
        partes = ["AOP nueva" if self.aop_nueva else "AOP existente",
                  "trámite existente (se completa)" if self.tramite else "trámite nuevo"]
        return ", ".join(partes)


# ---------------------------------------------------------------- lectura y conversión de textos

def leer(archivo):
    """Filas con datos de la hoja «Expedientes» (o la primera), como dicts por campo."""
    libro = load_workbook(archivo, read_only=True, data_only=True)
    try:
        hoja = libro[HOJA] if HOJA in libro.sheetnames else libro.worksheets[0]
        filas = hoja.iter_rows(values_only=True)
        encabezado = next(filas, ())
        indices = {}
        for j, titulo in enumerate(encabezado):
            campo = COLUMNAS.get(normalizar(titulo))
            if campo and campo not in indices:
                indices[campo] = j
        faltan = OBLIGATORIAS - set(indices)
        if faltan:
            raise PlanillaInvalida("Faltan columnas: " + ", ".join(sorted(faltan)) +
                                   ". Se esperan las de «LICENCIAS APROBADAS» (Tipo de Licencia, AOP, Codigo de Licencia…).")
        datos = []
        for n, fila in enumerate(filas, start=2):
            texto = {c: fila[j] for c, j in indices.items() if j < len(fila) and fila[j] not in (None, "")}
            texto = {c: v.strip() if isinstance(v, str) else v for c, v in texto.items()}
            if texto.get("aop") and texto.get("codigo"):
                datos.append((n, texto))
        return datos
    finally:
        libro.close()


def numero_de(texto):
    """("FNCA", "3105") del código de licencia o del número asignado; None si no tiene."""
    m = NUMERO.search(str(texto or ""))
    return (m.group(1).upper(), m.group(2).lstrip("0") or "0") if m else None


def fecha_de(valor):
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    m = re.search(r"(\d{1,2}) de ([a-z]+) (?:del? )?(\d{4})", normalizar(valor))
    if m and m.group(2) in MESES:
        try:
            return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
        except ValueError:
            return None
    return None


def tipo_licencia(texto):
    """(nombre limpio, actualizada): «DAA (ACTUALIZADA)» -> («DECLARATORIA … (DAA)», True)."""
    limpio = " ".join(str(texto).split())
    actualizada = "actualizad" in normalizar(limpio)
    limpio = re.sub(r"\s*\(\s*ACTUALIZAD[AO]\s*\)", "", limpio, flags=re.I).strip()
    limpio = re.sub(r"\(\s*CD\W*C3\s*\)", "(CD)", limpio, flags=re.I)  # «(CD–C3)» es la misma que «(CD)»
    limpio = re.sub(r"\s*\(", " (", limpio).replace("( ", "(")
    return limpio, actualizada


def numero_coordenada(valor):
    """Número de una coordenada escrita de cualquier forma: «797.964,20 m E», «Este 799164.00», «815416,045 m.E»."""
    if isinstance(valor, (int, float)):
        return float(valor)
    m = re.search(r"\d[\d.,\s]*\d|\d", str(valor or ""))
    if not m:
        return None
    t = m.group(0).replace(" ", "")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif t.count(",") == 1:
        t = t.replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    elif t.count(",") > 1:
        t = t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _sin_decimales_perdidos(valor, maximo):
    """814688234 (sin el punto decimal) -> 814688.234."""
    while valor > maximo:
        valor /= 10
    return valor


class Territorio:
    """Municipios (con su geometría) para ubicar y controlar las coordenadas."""

    def __init__(self):
        self.municipios = list(Municipio.objects.all())
        self.por_nombre = {normalizar(m.nombre): m for m in self.municipios}
        for e in Equivalencia.objects.filter(campo="municipio").exclude(valor_id=None):
            m = next((x for x in self.municipios if x.pk == e.valor_id), None)
            if m:
                self.por_nombre.setdefault(e.texto, m)

    def municipio(self, texto):
        clave = normalizar(texto)
        if clave in self.por_nombre:
            return self.por_nombre[clave]
        return next((m for k, m in self.por_nombre.items() if k and (clave.startswith(k) or k.startswith(clave))), None)

    def donde(self, punto):
        return next((m for m in self.municipios if m.geom and m.geom.contains(punto)), None)


def ubicar(este_txt, norte_txt, municipio, territorio):
    """(punto o None, [(prioridad, motivo)])."""
    este, norte = numero_coordenada(este_txt), numero_coordenada(norte_txt)
    if este is None or norte is None:
        return None, [(BAJA, "Sin coordenadas en la planilla")]
    avisos = []
    if este > 2_000_000 and norte < 2_000_000:
        este, norte = norte, este
        avisos.append((BAJA, "Este y norte estaban invertidos"))
    if abs(este - norte) < 1:
        return None, [(MEDIA, f"Coordenada dañada: este y norte son el mismo número ({este_txt})")]
    if este > 1_000_000 or norte > 10_000_000:
        este, norte = _sin_decimales_perdidos(este, 999_999), _sin_decimales_perdidos(norte, 9_999_999)
        avisos.append((MEDIA, "Coordenada corregida: le faltaba el punto decimal"))
    candidatos = []
    for zona in (19, 20):
        try:
            punto = Point(este, norte, srid=32700 + zona)
            punto.transform(4326)
        except Exception:
            continue
        cae = territorio.donde(punto)
        if cae is not None:
            candidatos.append((cae == municipio, zona, punto, cae))
    if not candidatos:
        return None, avisos + [(MEDIA, f"La coordenada ({este_txt}; {norte_txt}) cae fuera del departamento")]
    en_su_municipio, zona, punto, cae = max(candidatos, key=lambda c: c[0])
    if municipio and not en_su_municipio:
        avisos.append((MEDIA, f"La coordenada cae en {cae.nombre}, no en {municipio.nombre}"))
    return punto, avisos


# ---------------------------------------------------------------- análisis (no guarda nada)

class Indices:
    def __init__(self):
        self.aops = {}
        for aop in AOP.objects.filter(eliminado=False).only("id", "nombre", "clave"):
            self.aops.setdefault(aop.clave, []).append(aop)
        self.tramites = {}
        for t in Tramite.objects.filter(eliminado=False).exclude(numero_asignado="").select_related("aop"):
            num = numero_de(t.numero_asignado)
            if num:
                self.tramites.setdefault(num, []).append(t)
        self.territorio = Territorio()


def _elegir_aop(lic, indices):
    clave = normalizar(lic.aop_nombre)
    con_numero = indices.tramites.get(lic.numero, []) if lic.numero else []
    exactas = indices.aops.get(clave, [])
    if exactas:
        confirmadas = [a for a in exactas if any(t.aop_id == a.pk for t in con_numero)]
        lic.aop = (confirmadas or exactas)[0]
        if len(exactas) > 1 and not confirmadas:
            lic.marcar(BAJA, f"Hay {len(exactas)} AOP con este mismo nombre: se usó la #{lic.aop.pk}")
        return
    if con_numero:
        aops = {t.aop_id: t.aop for t in con_numero if not t.aop.eliminado}
        if aops:
            mejor = max(aops.values(), key=lambda a: SequenceMatcher(None, a.clave, clave).ratio())
            parecido = SequenceMatcher(None, mejor.clave, clave).ratio()
            numero = "-".join(lic.numero)
            if parecido >= PARECIDO_MINIMO:
                lic.aop = mejor
                lic.marcar(BAJA, f"Vinculada por el número {numero}; en el sistema se llama «{mejor.nombre}»")
                return
            lic.marcar(ALTA, f"El número {numero} es de la AOP «{mejor.nombre}» (#{mejor.pk}), con otro nombre: "
                             "se creó una AOP nueva; verifique si es la misma")
    lic.aop_nueva = True
    if not lic.revisar or lic.prioridad != ALTA:
        lic.marcar(ALTA, "AOP nueva: no se encontró en el sistema; verifique si ya existía con otro nombre")


def _elegir_tramite(lic, indices):
    if lic.aop is None or not lic.numero:
        return
    candidatos = [t for t in indices.tramites.get(lic.numero, []) if t.aop_id == lic.aop.pk]
    if not candidatos:
        return
    ultimo = max(candidatos, key=lambda t: (t.fecha_presentacion or t.fecha_resultado or date.min, t.pk))
    fecha = ultimo.fecha_resultado or ultimo.fecha_presentacion
    if lic.fecha and fecha and (lic.fecha - fecha).days > DIAS_MISMO_TRAMITE:
        lic.marcar(BAJA, f"Se creó un trámite nuevo: el último del sistema con el número {'-'.join(lic.numero)} "
                         f"(#{ultimo.pk}) es del {fecha:%d/%m/%Y}")
        return
    lic.tramite = ultimo


def analizar(filas, indices=None):
    indices = indices or Indices()
    vistos = set()
    resultado = []
    for n, texto in filas:
        lic = Licencia(fila=n, texto=texto, aop_nombre=" ".join(str(texto["aop"]).split()).strip(" ,"))
        lic.codigo = " ".join(str(texto["codigo"]).split())
        clave_codigo = normalizar(lic.codigo)
        if clave_codigo in vistos:
            lic.duplicada = True
            resultado.append(lic)
            continue
        vistos.add(clave_codigo)
        lic.numero = numero_de(lic.codigo)
        lic.categoria, lic.actualizada = tipo_licencia(texto.get("tipo_licencia", ""))
        if not lic.categoria:
            lic.marcar(MEDIA, "La planilla no dice el tipo de licencia")
        if "actualiz" in normalizar(texto.get("instrumento", "")):
            lic.actualizada = True
        lic.fecha = fecha_de(texto.get("fecha"))
        if texto.get("fecha") and lic.fecha is None:
            lic.marcar(MEDIA, f"Fecha de emisión ilegible: «{texto['fecha']}»")
        lic.sector = " ".join(str(texto.get("sector", "")).split())
        if texto.get("municipio"):
            lic.municipio = indices.territorio.municipio(str(texto["municipio"]).strip(" ,"))
            if lic.municipio is None:
                lic.marcar(MEDIA, f"Municipio no reconocido: «{texto['municipio']}»")
        _elegir_aop(lic, indices)
        _elegir_tramite(lic, indices)
        lic.punto, avisos = ubicar(texto.get("este"), texto.get("norte"), lic.municipio, indices.territorio)
        for prioridad, motivo in avisos:
            lic.marcar(prioridad, motivo)
        resultado.append(lic)
    return resultado


def resumen(licencias):
    validas = [x for x in licencias if not x.duplicada]
    return {
        "filas": len(licencias), "repetidas": len(licencias) - len(validas),
        "aop_existentes": sum(not x.aop_nueva for x in validas), "aop_nuevas": sum(x.aop_nueva for x in validas),
        "tramites_existentes": sum(x.tramite is not None for x in validas),
        "tramites_nuevos": sum(x.tramite is None for x in validas),
        "con_ubicacion": sum(x.punto is not None for x in validas),
        "revisar": {p: sum(x.prioridad == p for x in validas) for p in (ALTA, MEDIA, BAJA)},
    }


# ---------------------------------------------------------------- guardar (reversible)

class _Catalogos:
    def __init__(self, registro):
        self.registro = registro
        self.cache = {}

    def obtener(self, modelo, nombre, campo_equivalencia=None, **extra):
        nombre = " ".join(str(nombre).split())[:120]
        clave = normalizar(nombre)
        if not clave:
            return None
        if (modelo, clave) in self.cache:
            return self.cache[(modelo, clave)]
        obj = None
        if campo_equivalencia:
            eq = Equivalencia.objects.filter(campo=campo_equivalencia, texto=clave).exclude(valor_id=None).first()
            obj = modelo.objects.filter(pk=eq.valor_id).first() if eq else None
        obj = obj or modelo.objects.filter(clave=clave).first()
        if obj is None:
            obj = modelo.objects.create(nombre=nombre, **extra)
            self.registro.creado(obj)
        self.cache[(modelo, clave)] = obj
        return obj


def _tipo_documento(codigo):
    texto = normalizar(codigo)
    for sigla, patron in (("PPM-PASA", "ppm pasa"), ("LASP", "lasp"), ("MA", " ma ")):
        if patron in f" {texto} ":
            return TipoDocumentoAmbiental.objects.filter(sigla=sigla).first()
    return None


def _anotar_revision(tramite, lic):
    if not lic.revisar:
        return
    actual = tramite.revisar_prioridad
    if not actual or ORDEN_PRIORIDAD[lic.prioridad] < ORDEN_PRIORIDAD[actual]:
        tramite.revisar_prioridad = lic.prioridad
    nuevo = f"Licencias aprobadas (fila {lic.fila}): {lic.motivos}"
    tramite.revisar_motivo = f"{tramite.revisar_motivo}\n{nuevo}".strip() if tramite.revisar_motivo else nuevo


@transaction.atomic
def guardar(licencias, usuario, importacion):
    registro = Registro()
    catalogos = _Catalogos(registro)
    aops_nuevas = {}
    creados = actualizados = 0
    for lic in licencias:
        if lic.duplicada:
            continue
        categoria = catalogos.obtener(Categoria, lic.categoria, "categoria", es_final=True)
        sector = catalogos.obtener(Sector, lic.sector, None) if lic.sector else None
        representante = str(lic.texto.get("representante") or "").strip()[:150]

        # AOP
        aop = lic.aop
        if aop is None:
            aop = aops_nuevas.get(normalizar(lic.aop_nombre))
        if aop is None:
            persona = _persona(representante, registro) if representante else None
            aop = AOP.objects.create(nombre=lic.aop_nombre[:300], representante=persona, sector=sector, ubicacion=lic.punto)
            registro.creado(aop)
            if lic.municipio:
                aop.municipios.add(lic.municipio)
            aops_nuevas[normalizar(lic.aop_nombre)] = aop
        else:
            aop.refresh_from_db()
            previa = _version(aop)
            if lic.municipio and not aop.municipios.exists():
                aop.municipios.add(lic.municipio)   # crea una versión en el historial (m2m): va antes de guardar
                registro.relacion(aop, municipio=lic.municipio.pk)
            cambios = {}
            if sector and not aop.sector_id:
                cambios["sector"] = sector
            if lic.punto and aop.ubicacion is None:
                cambios["ubicacion"] = lic.punto
            elif lic.punto and aop.ubicacion is not None and aop.ubicacion.distance(lic.punto) > 0.001:  # ~100 m
                lic.marcar(BAJA, "La AOP ya tenía otra ubicación: se conservó la anterior")
            if representante and not aop.representante_id:
                cambios["representante"] = _persona(representante, registro)
            if cambios:
                for k, v in cambios.items():
                    setattr(aop, k, v)
                aop._history_user = usuario
                aop.save()
                registro.actualizado(aop, previa)

        # Trámite
        original = {k: str(v) for k, v in lic.texto.items()}
        t = lic.tramite
        if t is None:
            t = Tramite(aop=aop, registrado_por=usuario, numero_asignado="-".join(lic.numero) if lic.numero else "",
                        tipo_documento=_tipo_documento(lic.codigo), categoria=categoria, fecha_resultado=lic.fecha,
                        codigo_licencia=lic.codigo[:200], texto_original=original,
                        tipo_ingreso=catalogos.obtener(TipoIngreso, "Actualización", "tipo_ingreso") if lic.actualizada else None,
                        observaciones="Importado de la planilla de licencias aprobadas.")
            _anotar_revision(t, lic)
            t._history_user = usuario
            t.save()
            registro.creado(t)
            creados += 1
            continue
        t.refresh_from_db()
        previa = _version(t)
        if not t.categoria_id:
            t.categoria = categoria
        elif categoria and t.categoria_id != categoria.pk:
            lic.marcar(MEDIA, f"El trámite tenía la categoría «{t.categoria}»; la planilla dice «{categoria}»")
        if not t.fecha_resultado:
            t.fecha_resultado = lic.fecha
        elif lic.fecha and abs((t.fecha_resultado - lic.fecha).days) > DIAS_FECHA_DISTINTA:
            lic.marcar(MEDIA, f"Fecha del resultado distinta: {t.fecha_resultado:%d/%m/%Y} en el sistema, "
                              f"{lic.fecha:%d/%m/%Y} en la planilla")
        if lic.actualizada and not t.tipo_ingreso_id:
            t.tipo_ingreso = catalogos.obtener(TipoIngreso, "Actualización", "tipo_ingreso")
        if not t.codigo_licencia:
            t.codigo_licencia = lic.codigo[:200]
        _anotar_revision(t, lic)
        t._history_user = usuario
        t._change_reason = "Licencias aprobadas"
        t.save()
        registro.actualizado(t, previa)
        actualizados += 1

    tipos = {}
    for obj, accion, previa, importada, extra in registro.cambios:
        modelo = type(obj)
        tipos.setdefault(modelo, ContentType.objects.get_for_model(modelo))
        Cambio.objects.create(importacion=importacion, tipo_contenido=tipos[modelo], objeto_id=obj.pk, accion=accion,
                              version_previa=previa, version_importada=importada, extra=extra or {})
    importacion.estado = Importacion.APLICADA
    importacion.aplicada_en = timezone.now()
    importacion.resumen = {**resumen(licencias), "creados": creados, "actualizados": actualizados}
    importacion.save()
    return creados, actualizados
