"""
Carga de trámites desde texto (etapas 11.4 y 11.5): la fila «Pegar desde Excel» de la tabla
y la importación de planillas del administrador usan la misma conversión.

Una fila llega como {campo: valor tal como se escribió}. `convertir_fila` la traduce a datos
del sistema y marca:
- errores (rojo): impiden guardar (AOP vacía, fecha imposible…);
- avisos (amarillo): se guarda igual, pero el valor no coincide con la configuración, o algo
  parece raro (mes que no coincide con la fecha, AOP parecida a otra). El texto escrito queda
  en `texto_original` para el revisor de datos (§11.6). No se adivina: se sugiere.

`guardar` crea todo dentro de una importación (importador.Importacion) para poder revertirla.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import Persona
from core.texto import normalizar, similitud
from importador.models import Cambio, Importacion
from proyectos.models import Proyecto
from territorio.models import Municipio

from .models import AOP, Categoria, Equivalencia, TipoDocumentoAmbiental, TipoIngreso, Tramite

# ---------------------------------------------------------------- campos

# clave: (título en pantalla, encabezados que se reconocen al importar — ya normalizados)
CAMPOS = {
    "ignorar": ("— No importar —", []),
    "id_planilla": ("ID de la planilla (no se guarda)", ["id"]),
    "numero": ("N.º de folder", ["numero", "nro", "n", "no", "num", "numero de folder", "n de folder"]),
    "municipios": ("Municipio", ["municipio", "municipios"]),
    "numero_asignado": ("Número asignado", ["numero asignado", "numero_asignado"]),
    "fecha_presentacion": ("Fecha de presentación", ["primera fecha presentacion", "primera fecha de presentacion",
                                                     "fecha de presentacion", "fecha presentacion", "fecha"]),
    "mes": ("Mes de ingreso", ["mes ingreso", "mes de ingreso", "mes"]),
    "anio": ("Año de ingreso", ["ano ingreso", "ano de ingreso", "ano", "anio", "gestion ingreso"]),
    "aop": ("Nombre AOP", ["nombre aop", "aop", "nombre de la aop"]),
    "tipo_documento": ("Tipo de documento", ["tipo de doc", "tipo de documento", "tipo documento", "tipo doc"]),
    "gestion_documento": ("Gestión del documento", ["gestion del documento", "gestion documento"]),
    "representante": ("Representante legal", ["representante legal", "representante s legal es", "representantes legales",
                                              "representante"]),
    "consultor": ("Consultor", ["nombre consultor", "nombre cosultor", "consultor"]),
    "telefono": ("Teléfono", ["telefono", "celular", "telefono consultor"]),
    "correo": ("Correo del representante", ["correo electronico del r l", "correo electronico rl", "correo electronico",
                                            "correo", "email", "correo del representante"]),
    "tipo_ingreso": ("Tipo de ingreso", ["tipo de ingreso", "tipo ingreso", "ingreso"]),
    "tecnico": ("Técnico", ["tecnico", "tecnico 1", "tecnico1"]),
    "legal": ("Legal", ["legal"]),
    "categoria": ("Categoría / resultado", ["categoria resultado", "categoria", "resultado"]),
    "fecha_resultado": ("Fecha del resultado", ["fecha del resultado", "fecha resultado", "elab not lic"]),
    "entregado": ("Entregado", ["entregado"]),
    "fecha_recepcion": ("Fecha de recepción", ["fecha de recepcion", "fecha recepcion"]),
    "nro_recepcion": ("N.º de recepción", ["n o de recepcion", "n de recepcion", "nro de recepcion", "numero de recepcion"]),
    "recepcion": ("Recepción «SI-REC.dd/mm/aaaa-n.º»", ["firma", "recepcion"]),
    "observaciones": ("Observaciones", ["observaciones", "observacion", "obs"]),
    "proyecto": ("Proyecto (código)", ["proyecto", "codigo proyecto"]),
}
TITULO = {k: v[0] for k, v in CAMPOS.items()}
LARGO = {c: Tramite._meta.get_field(c).max_length for c in
         ("numero", "numero_asignado", "gestion_documento", "tecnico", "legal", "nro_recepcion")}
LARGO["telefono"] = Persona._meta.get_field("telefono").max_length

# Columnas de la fila para pegar: el mismo orden de la planilla que llega en el CD (PLANTILLA A:L),
# así se copia la fila entera desde la columna ID. El N.º de folder va al final y lo propone el sistema.
FILA_PEGAR = {
    "tramites": ["id_planilla", "municipios", "numero_asignado", "fecha_presentacion", "mes", "anio", "aop",
                 "tipo_documento", "representante", "consultor", "telefono", "correo", "numero"],
    "consultas": ["id_planilla", "municipios", "numero_asignado", "fecha_presentacion", "mes", "anio", "aop",
                  "tipo_documento", "representante", "consultor", "telefono", "correo", "numero"],
}

# Planillas de la app anterior (Google Sheets): sus encabezados no dicen lo que contienen (§11.1).
PLANILLA_ANTERIOR = {
    "irap": {"id": "ignorar", "numero": "numero", "entrega": "tipo_ingreso", "estado doc": "categoria",
             "elab not lic": "fecha_resultado", "firma": "recepcion", "tecnico 1": "tecnico", "entrada": "ignorar",
             "salida": "ignorar", "recepcion": "ignorar", "registrado por": "ignorar", "eliminado": "ignorar"},
    "consulta": {"id": "ignorar", "numero": "numero", "salida": "tipo_ingreso", "entrega": "categoria",
                 "estado doc": "fecha_resultado", "recepcion": "recepcion", "firma": "ignorar", "entrada": "ignorar",
                 "tecnico 1": "tecnico", "registrado por": "ignorar", "eliminado": "ignorar"},
}


def detectar_planilla(encabezados):
    """«irap» o «consulta» si los encabezados son los de la app anterior; None si no."""
    claves = {normalizar(e) for e in encabezados if e}
    if "estado doc" in claves and "elab not lic" in claves:
        return "irap"
    if "estado doc" in claves and "salida" in claves:
        return "consulta"
    return None


def mapear_encabezados(encabezados, planilla=None):
    """[campo por columna] según el nombre del encabezado (y la planilla anterior, si corresponde)."""
    especial = PLANILLA_ANTERIOR.get(planilla, {})
    por_nombre = {s: k for k, (_, sinonimos) in CAMPOS.items() for s in sinonimos}
    por_nombre.update({normalizar(t): k for k, t in TITULO.items() if k != "ignorar"})
    usados, resultado = set(), []
    for e in encabezados:
        n = normalizar(e)
        campo = especial.get(n) or por_nombre.get(n) or "ignorar"
        if campo not in ("ignorar",) and campo in usados:
            campo = "ignorar"  # dos columnas para lo mismo: solo la primera
        usados.add(campo)
        resultado.append(campo)
    return resultado


# ---------------------------------------------------------------- conversión de valores


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    if isinstance(valor, (datetime, date)):
        return f"{valor:%d/%m/%Y}"
    return str(valor).strip()


def _una_linea(valor):
    return " ".join(_texto(valor).split())


def _personas(valor):
    """Varias personas en una celda (una por línea) → «A / B»."""
    partes = [" ".join(p.split()) for p in re.split(r"[\r\n]+", _texto(valor))]
    return " / ".join(p for p in partes if p)


def _entero(valor):
    t = _texto(valor)
    return int(t) if re.fullmatch(r"\d{1,4}", t) else None


def fecha_de(valor, mes=None, hoy=None):
    """(fecha, aviso). Acepta fecha de Excel, número de serie, dd/mm/aaaa, aaaa-mm-dd y mm/dd/aaaa
    (la app anterior guardaba así). Si día y mes se pueden invertir, decide con el mes de ingreso o,
    si no lo hay, evita fechas futuras. Lanza ValueError si no es una fecha."""
    hoy = hoy or date.today()
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        # Google Sheets guardó algunas fechas con día y mes invertidos: el mes de ingreso lo delata.
        if mes and valor.day <= 12 and mes == valor.day != valor.month:
            invertida = _invertir(valor)
            return invertida, f"{valor:%d/%m/%Y}: se tomó como {invertida:%d/%m/%Y} por el mes de ingreso ({mes})."
        return valor, None
    if isinstance(valor, (int, float)) and 20000 < valor < 80000:
        return date(1899, 12, 30) + timedelta(days=int(valor)), None
    t = _texto(valor)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?", t)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3])), None
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})(?:\s.*)?", t)
    if not m:
        raise ValueError(f"«{t}» no es una fecha (dd/mm/aaaa).")
    a, b, anio = int(m[1]), int(m[2]), int(m[3])
    anio += 2000 if anio < 100 else 0

    def crear(d, mm):
        try:
            return date(anio, mm, d)
        except ValueError:
            return None

    dm, md = crear(a, b), crear(b, a)  # día/mes (Bolivia) o mes/día
    if not dm and not md:
        raise ValueError(f"«{t}» no es una fecha válida.")
    if not dm or not md or dm == md:
        return dm or md, None
    if mes in (a, b):
        return (dm if mes == b else md), None
    if dm > hoy >= md:
        return md, f"«{t}»: se tomó como mes/día ({md:%d/%m/%Y}) porque al revés queda en el futuro."
    return dm, None


def _invertir(fecha):
    """Día y mes intercambiados, o None si no se puede."""
    try:
        return date(fecha.year, fecha.day, fecha.month)
    except ValueError:
        return None


def _recepcion(valor):
    """«SI-REC.23/02/2026-0120» → (entregado, fecha, número); «SI» → (True, None, "")."""
    t = _una_linea(valor).upper()
    if not t:
        return None
    # También «SIREC.24/07/2026-1029» y «REC.REC.27/04/2026-474» (sin «SI»: tener fecha de recepción ya es entregado).
    m = re.match(r"^(SI|NO)?\W*(?:REC\W*)*(\d{1,2}/\d{1,2}/\d{2,4})?\W*(\S*)$", t)
    if not m or not (m[1] or m[2]):
        return None
    fecha = None
    if m[2]:
        try:
            fecha, _ = fecha_de(m[2])
        except ValueError:
            return None
    return m[1] != "NO", fecha, m[3]


# ---------------------------------------------------------------- resolución contra la configuración


class Contexto:
    """Listas configuradas y equivalencias, cargadas una vez por lote."""

    def __init__(self):
        self.municipios = {normalizar(m.nombre): m for m in Municipio.objects.select_related("provincia")}
        # Una provincia con un solo municipio se reconoce por su nombre («Cercado» → Cochabamba).
        por_provincia = {}
        for m in self.municipios.values():
            por_provincia.setdefault(normalizar(m.provincia.nombre), []).append(m)
        self.por_provincia = {p: ms[0] for p, ms in por_provincia.items() if len(ms) == 1}
        self.listas = {
            "tipo_documento": list(TipoDocumentoAmbiental.objects.all()),
            "tipo_ingreso": list(TipoIngreso.objects.all()),
            "categoria": list(Categoria.objects.all()),
        }
        self.equivalencias = {(e.campo, e.texto): e for e in Equivalencia.objects.all()}
        self.consulta = TipoDocumentoAmbiental.objects.filter(es_consulta_categoria=True, activo=True).order_by("id").first()
        self.aops = {}
        for a in AOP.objects.filter(eliminado=False).only("id", "nombre", "clave"):
            self.aops.setdefault(a.clave, a)
        self.hoy = date.today()

    def sugerir(self, texto, nombres, n=3):
        clave = normalizar(texto)

        def puntaje(x):
            nombre = normalizar(x)
            # Abreviatura («cbba» → Cochabamba): misma inicial y sus letras en orden dentro del nombre.
            letras = iter(nombre)
            if len(clave) >= 2 and clave[0] == nombre[:1] and all(c in letras for c in clave.replace(" ", "")):
                return 1
            return similitud(clave, nombre)

        puntajes = sorted(((puntaje(x), x) for x in nombres), reverse=True)
        return [x for p, x in puntajes[:n] if p >= 0.5]

    def municipio(self, texto):
        n = normalizar(texto)
        eq = self.equivalencias.get(("municipio", n))
        if eq and eq.valor_id:
            return next((m for m in self.municipios.values() if m.pk == eq.valor_id), None)
        return self.municipios.get(n) or self.por_provincia.get(n)

    def de_lista(self, campo, texto):
        n = normalizar(texto)
        eq = self.equivalencias.get((campo, n))
        if eq and eq.valor_id:
            return next((x for x in self.listas[campo] if x.pk == eq.valor_id), None)
        for x in self.listas[campo]:
            if n in (normalizar(x.nombre), normalizar(getattr(x, "sigla", "") or "")):
                return x
        # «INFORME DE MONITOREO AMBIENTAL (IMA)» o «IMA 2025-2026»: la sigla entre paréntesis o al inicio.
        if campo == "tipo_documento":
            m = re.search(r"\(([^)]+)\)", texto) or re.match(r"\s*([A-Za-z\-]+)\s+\d{4}", texto)
            if m:
                return self.de_lista(campo, m[1])
        return None

    def parecidas(self, nombre, n=4):
        clave = normalizar(nombre)
        puntajes = sorted(((similitud(clave, k), a) for k, a in self.aops.items()), key=lambda x: -x[0])
        return [a for p, a in puntajes[:n] if p >= 0.82]


@dataclass
class Fila:
    numero: int  # fila en la planilla o en la grilla
    crudo: dict
    datos: dict = field(default_factory=dict)
    errores: dict = field(default_factory=dict)
    avisos: dict = field(default_factory=dict)
    sugerencias: dict = field(default_factory=dict)
    original: dict = field(default_factory=dict)
    aop: object = None          # AOP existente (o None = nueva)
    parecidas: list = field(default_factory=list)

    def como_dict(self):
        return {"fila": self.numero, "errores": self.errores, "avisos": self.avisos, "sugerencias": self.sugerencias,
                "aop": ({"id": self.aop.pk, "nombre": self.aop.nombre} if self.aop else None),
                "parecidas": [{"id": a.pk, "nombre": a.nombre} for a in self.parecidas]}


def partes_municipios(texto):
    """«Sacaba y Colomi», «Sacaba, Colomi», «Sacaba / Colomi» → ["Sacaba", "Colomi"]."""
    return [p.strip() for p in re.split(r"\s*(?:,|;|/|\by\b|\be\b)\s*", _una_linea(texto), flags=re.I) if p.strip()]


def _parece_fecha(valor):
    """Fecha, número de serie o texto con forma de fecha (aunque sea imposible, como «30/02/2025» o «##########»)."""
    if isinstance(valor, (date, int, float)):
        return True
    return bool(re.search(r"\d+\s*/+\s*\d+|^#+$", _texto(valor)))


def _reubicar(crudo, ctx):
    """Planillas antiguas: las columnas cambiaron de uso con los años (en Consulta_Categoria 2025 el resultado está en
    «Estado_Doc» y en 2026 en «Entrega»). Si un valor claramente pertenece a otro campo que está vacío, se mueve."""
    c = dict(crudo)

    def vacio(campo):
        return not _texto(c.get(campo))

    def mover(desde, hacia):
        c[hacia] = c.pop(desde)

    if not vacio("categoria") and vacio("tipo_ingreso") and ctx.de_lista("tipo_ingreso", _una_linea(c["categoria"])):
        mover("categoria", "tipo_ingreso")
    if not vacio("fecha_resultado") and not _parece_fecha(c["fecha_resultado"]) and vacio("categoria"):
        mover("fecha_resultado", "categoria")
    if not vacio("tipo_ingreso") and _parece_fecha(c["tipo_ingreso"]) and vacio("fecha_resultado"):
        mover("tipo_ingreso", "fecha_resultado")
    return c


def convertir_fila(numero, crudo, destino, ctx, aop_elegida=None, lote=False):
    """crudo = {campo: valor}. destino = «tramites» o «consultas». aop_elegida = id de una AOP parecida que el usuario
    eligió en la grilla (0 = crear nueva aunque se parezca). lote = importación de una planilla: una fecha imposible
    no descarta la fila, queda vacía con su texto para el revisor."""
    f = Fila(numero, crudo)  # f.crudo queda tal como llegó (texto original por columna)
    d = f.datos
    if lote:
        crudo = _reubicar(crudo, ctx)
    texto = {k: _una_linea(v) for k, v in crudo.items() if k not in ("ignorar", "id_planilla")}

    # AOP (obligatoria): la misma (sin mayúsculas ni tildes) = reingreso; parecida = aviso.
    nombre = texto.get("aop", "").strip("“”\"' ")[:300]
    if not nombre:
        f.errores["aop"] = "Falta el nombre de la AOP."
    else:
        d["aop_nombre"] = nombre
        f.aop = ctx.aops.get(normalizar(nombre))
        if f.aop is None and aop_elegida:
            f.aop = AOP.objects.filter(pk=aop_elegida, eliminado=False).first()
        if f.aop is None and aop_elegida != 0:
            f.parecidas = ctx.parecidas(nombre)
            if f.parecidas:
                f.avisos["aop"] = "AOP nueva parecida a otra(s): elija si es la misma o confirme que es nueva."

    # Municipios: varios separados por coma, «y», «/» o «;».
    if texto.get("municipios"):
        encontrados, faltan = [], []
        for p in partes_municipios(texto["municipios"]):
            m = ctx.municipio(p)
            (encontrados if m else faltan).append(m or p)
        d["municipios"] = encontrados
        if faltan:
            f.original["municipios"] = texto["municipios"]
            f.avisos["municipios"] = f"No es un municipio de la lista: {', '.join(faltan)}."
            f.sugerencias["municipios"] = ctx.sugerir(faltan[0], [m.nombre for m in ctx.municipios.values()])

    # Fechas
    mes, anio = _entero(crudo.get("mes")), _entero(crudo.get("anio"))
    for campo in ("fecha_presentacion", "fecha_resultado", "fecha_recepcion"):
        valor = crudo.get(campo)
        if valor in (None, "") or (isinstance(valor, str) and not valor.strip()):
            continue
        try:
            fecha, aviso = fecha_de(valor, mes if campo == "fecha_presentacion" else None, ctx.hoy)
        except ValueError as e:
            f.errores[campo] = str(e)
            continue
        if fecha.year > ctx.hoy.year + 1:
            f.errores[campo] = f"«{_texto(valor)}»: el año {fecha.year} es imposible."
            continue
        d[campo] = fecha
        if aviso:
            f.avisos[campo] = aviso
            f.original[campo] = _texto(valor)
        elif fecha > ctx.hoy:
            f.avisos[campo] = f"Fecha posterior a hoy ({fecha:%d/%m/%Y})."
    if d.get("fecha_presentacion") and d.get("fecha_resultado") and d["fecha_resultado"] < d["fecha_presentacion"]:
        fp = d["fecha_presentacion"]
        invertida = _invertir(fp) if fp.day <= 12 and "fecha_presentacion" not in f.original else None
        if invertida and invertida <= d["fecha_resultado"] and not (mes and mes != invertida.month):
            d["fecha_presentacion"] = invertida
            f.avisos["fecha_presentacion"] = (f"{fp:%d/%m/%Y} es posterior al resultado: se tomó como {invertida:%d/%m/%Y} "
                                              "(día y mes invertidos).")
            f.original["fecha_presentacion"] = _texto(crudo.get("fecha_presentacion"))
        else:
            f.errores["fecha_resultado"] = "No puede ser anterior a la fecha de presentación."
    if d.get("fecha_presentacion"):
        fp = d["fecha_presentacion"]
        if mes and mes != fp.month:
            f.avisos["mes"] = f"El mes de ingreso ({mes}) no coincide con la fecha ({fp:%d/%m/%Y})."
            f.original["mes"] = str(mes)
        if anio and anio != fp.year:
            f.avisos["anio"] = f"El año de ingreso ({anio}) no coincide con la fecha ({fp:%d/%m/%Y})."
            f.original["anio"] = str(anio)

    # Listas configuradas: si no coincide, queda vacía con el texto original (revisor de datos).
    for campo in ("tipo_documento", "tipo_ingreso", "categoria"):
        if texto.get(campo):
            valor = ctx.de_lista(campo, texto[campo])
            if valor:
                d[campo] = valor
            else:
                f.original[campo] = texto[campo]
                f.avisos[campo] = f"«{texto[campo]}» no está en la configuración."
                f.sugerencias[campo] = ctx.sugerir(texto[campo], [x.nombre for x in ctx.listas[campo] if x.activo])
    if not texto.get("gestion_documento"):
        # «IMA 2025-2026» en el tipo o en el número asignado (así lo escribía la app anterior).
        m = re.search(r"\b(20\d{2})\s*[-/]\s*(20\d{2})\b", f"{texto.get('tipo_documento', '')} {texto.get('numero_asignado', '')}")
        if m:
            d["gestion_documento"] = f"{m[1]}-{m[2]}"
    # Consultas de categoría: el tipo es siempre el de consulta (CNCA); en IRAP, un tipo de consulta es un aviso.
    if destino == "consultas" and ctx.consulta:
        f.avisos.pop("tipo_documento", None)
        f.sugerencias.pop("tipo_documento", None)
        if texto.get("tipo_documento") and d.get("tipo_documento") != ctx.consulta:
            f.avisos["tipo_documento"] = f"Se guarda como {ctx.consulta.sigla or ctx.consulta} (consulta de categoría)."
        d["tipo_documento"] = ctx.consulta
    elif destino == "tramites" and d.get("tipo_documento") and d["tipo_documento"].es_consulta_categoria:
        f.avisos["tipo_documento"] = "Es una consulta de categoría: debería ingresarse en esa pestaña."

    # Texto simple
    for campo in ("numero", "numero_asignado", "gestion_documento", "tecnico", "legal", "nro_recepcion", "telefono"):
        if texto.get(campo):
            largo = LARGO[campo]
            if len(texto[campo]) > largo:
                f.avisos[campo] = f"Muy largo: se guardan los primeros {largo} caracteres."
            d.setdefault(campo, texto[campo][:largo])
    for campo in ("tecnico", "legal"):
        eq = ctx.equivalencias.get((campo, normalizar(texto.get(campo, ""))))
        if eq and eq.valor_texto:
            d[campo] = eq.valor_texto
    if crudo.get("observaciones"):
        d["observaciones"] = _texto(crudo["observaciones"])
    for campo in ("representante", "consultor"):
        if _texto(crudo.get(campo)):
            d[campo] = _personas(crudo[campo])[:150]
    if texto.get("correo"):
        correo = texto["correo"].lower()
        try:
            validate_email(correo)
            d["correo"] = correo
        except ValidationError:
            f.avisos["correo"] = f"«{texto['correo']}» no parece un correo."
            f.original["correo"] = texto["correo"]

    # Entrega / recepción
    if texto.get("entregado"):
        n = normalizar(texto["entregado"])
        if n in ("si", "s", "x", "1", "true", "verdadero"):
            d["entregado"] = True
        elif n not in ("no", "n", "0", "false", "falso"):
            f.avisos["entregado"] = f"«{texto['entregado']}»: use Sí o No."
    if texto.get("recepcion"):
        r = _recepcion(texto["recepcion"])
        if r:
            d["entregado"], fecha, nro = r
            if fecha and fecha.year > ctx.hoy.year + 1:
                f.avisos["recepcion"] = f"«{texto['recepcion']}»: el año {fecha.year} es imposible; la fecha queda vacía."
                f.original["recepcion"] = texto["recepcion"]
            elif fecha:
                d.setdefault("fecha_recepcion", fecha)
            if nro:
                d.setdefault("nro_recepcion", nro)
        else:
            f.original["recepcion"] = texto["recepcion"]
            f.avisos["recepcion"] = f"«{texto['recepcion']}» no tiene la forma SI-REC.dd/mm/aaaa-número."

    if texto.get("proyecto"):
        codigo = texto["proyecto"].split("–")[0].split(" - ")[0].strip()
        proyecto = Proyecto.objects.vigentes().filter(codigo__iexact=codigo).first()
        if proyecto:
            d["proyecto"] = proyecto
        else:
            f.avisos["proyecto"] = f"No existe el proyecto «{codigo}»: se guarda sin vínculo."
            f.original["proyecto"] = texto["proyecto"]
    if lote:
        for campo in ("fecha_presentacion", "fecha_resultado", "fecha_recepcion"):
            if campo in f.errores:
                f.avisos[campo] = f.errores.pop(campo) + " Queda vacía."
                f.original[campo] = _texto(crudo.get(campo))
                d.pop(campo, None)
    return f


# ---------------------------------------------------------------- guardar


def siguiente_numero(destino, anio=None):
    """El N.º de folder que sigue en la pestaña: la numeración vuelve a 1 cada año («2158 - 2026»)."""
    anio = anio or date.today().year
    qs = Tramite.objects.filter(eliminado=False).filter(
        # Sin fecha cuentan solo los registrados en el formulario (los que vienen de una planilla no tienen año fiable).
        Q(fecha_presentacion__year=anio) | Q(fecha_presentacion__isnull=True, creado_en__year=anio, texto_original={}))
    consultas = {"tipo_documento__es_consulta_categoria": True}
    qs = qs.filter(**consultas) if destino == "consultas" else qs.exclude(**consultas)
    # El año de la numeración es el «Año de ingreso» de la planilla cuando lo hay (hay ingresos de diciembre con
    # fecha del año siguiente mal escrita: siguen la numeración de su año).
    numeros = [int(n) for n, a in qs.values_list("numero", "texto_original__anio")
               if n and n.isdigit() and (not a or str(a) == str(anio))]
    return max(numeros, default=0) + 1


class Registro:
    """Cambios hechos al guardar (para la importación reversible)."""

    def __init__(self):
        self.cambios = []
        self.personas = {}     # nombre en minúsculas -> Persona (evita una consulta por fila en cargas grandes)
        self.municipios = {}   # aop.pk -> ids de sus municipios
        self._indice = {}  # (modelo, pk) -> posición: un objeto tocado varias veces en el lote se registra una vez

    def creado(self, obj):
        self._indice[(type(obj), obj.pk)] = len(self.cambios)
        self.cambios.append((obj, Cambio.CREADO, None, None, None))

    def relacion(self, obj, **extra):
        if (type(obj), obj.pk) in self._indice and self.cambios[self._indice[(type(obj), obj.pk)]][1] == Cambio.CREADO:
            return  # creado en este lote: revertir lo borra con sus relaciones
        self.cambios.append((obj, Cambio.RELACION, None, None, extra))

    def actualizado(self, obj, previa):
        i = self._indice.get((type(obj), obj.pk))
        if i is None:
            self._indice[(type(obj), obj.pk)] = len(self.cambios)
            self.cambios.append((obj, Cambio.ACTUALIZADO, previa, _version(obj), None))
        elif self.cambios[i][1] == Cambio.ACTUALIZADO:
            # Se conserva la versión de antes del lote y se toma la última como «importada».
            self.cambios[i] = (obj, Cambio.ACTUALIZADO, self.cambios[i][2], _version(obj), None)
        # si se creó en este mismo lote, revertir lo borra: no hace falta registrar la actualización


def _version(obj):
    return obj.history.order_by("-history_id").values_list("history_id", flat=True).first()


def _persona(nombre, registro, telefono="", correo=""):
    clave = nombre.lower()
    persona = registro.personas.get(clave)
    if persona is None:
        persona = Persona.objects.filter(nombre__iexact=nombre).order_by("id").first()
    if persona is None:
        persona = Persona.objects.create(nombre=nombre, telefono=telefono, correo=correo)
        registro.creado(persona)
        registro.personas[clave] = persona
        return persona
    registro.personas[clave] = persona
    cambios = {k: v for k, v in (("telefono", telefono), ("correo", correo)) if v and getattr(persona, k) != v}
    if cambios:
        previa = _version(persona)
        for k, v in cambios.items():
            setattr(persona, k, v)
        persona.save()
        registro.actualizado(persona, previa)
    return persona


def _guardar_aop(f, registro):
    d = f.datos
    rep = _persona(d["representante"], registro, "" if d.get("consultor") else d.get("telefono", ""),
                   d.get("correo", "")) if d.get("representante") else None
    con = _persona(d["consultor"], registro, d.get("telefono", "")) if d.get("consultor") else None
    aop = f.aop
    if aop is None:
        aop = AOP.objects.create(nombre=d["aop_nombre"], representante=rep, consultor=con)
        registro.creado(aop)
    else:
        # Reingreso: se completan o actualizan los datos de la AOP con lo nuevo que llegó.
        cambios = {k: v for k, v in (("representante", rep), ("consultor", con)) if v and getattr(aop, f"{k}_id") != v.pk}
        if cambios:
            previa = _version(aop)
            for k, v in cambios.items():
                setattr(aop, k, v)
            aop.save()
            registro.actualizado(aop, previa)
    if aop.pk not in registro.municipios:
        registro.municipios[aop.pk] = set(aop.municipios.values_list("pk", flat=True))
    tiene = registro.municipios[aop.pk]
    nuevos = [m for m in dict.fromkeys(d.get("municipios", [])) if m.pk not in tiene]
    if nuevos:
        aop.municipios.add(*nuevos)
        tiene.update(m.pk for m in nuevos)
        for m in nuevos:
            registro.relacion(aop, municipio=m.pk)
    return aop


CAMPOS_TRAMITE = ["numero", "numero_asignado", "tipo_documento", "gestion_documento", "fecha_presentacion", "tipo_ingreso",
                  "tecnico", "legal", "categoria", "fecha_resultado", "entregado", "fecha_recepcion", "nro_recepcion",
                  "observaciones", "proyecto"]


@transaction.atomic
def guardar(filas, destino, usuario, importacion):
    """Crea los trámites de filas sin errores y deja el registro de cambios en la importación."""
    registro = Registro()
    anio = date.today().year
    numero = siguiente_numero(destino, anio)
    creados = []
    aops = {}  # la misma AOP nueva en varias filas del lote se crea una sola vez
    for f in filas:
        clave = normalizar(f.datos["aop_nombre"])
        if f.aop is None and clave in aops:
            f.aop = aops[clave]
        aop = _guardar_aop(f, registro)
        aops[clave] = aop
        datos = {k: f.datos[k] for k in CAMPOS_TRAMITE if k in f.datos}
        # El número que falta se propone solo para los ingresos de este año (los antiguos quedan sin número).
        del_anio = not datos.get("fecha_presentacion") or datos["fecha_presentacion"].year == anio
        if not datos.get("numero") and del_anio:
            datos["numero"] = str(numero)
        if del_anio and datos.get("numero", "").isdigit():
            numero = max(numero, int(datos["numero"])) + 1
        # La fila completa tal como llegó (para el revisor y para ver de dónde salió cada dato).
        original = {k: _texto(v) for k, v in f.crudo.items() if k != "ignorar" and _texto(v)}
        tramite = Tramite.objects.create(aop=aop, registrado_por=usuario, texto_original=original, **datos)
        registro.creado(tramite)
        creados.append(tramite)

    tipos = {}
    for obj, accion, previa, importada, extra in registro.cambios:
        modelo = type(obj)
        tipos.setdefault(modelo, ContentType.objects.get_for_model(modelo))
        Cambio.objects.create(importacion=importacion, tipo_contenido=tipos[modelo], objeto_id=obj.pk, accion=accion,
                              version_previa=previa, version_importada=importada, extra=extra or {})
    importacion.estado = Importacion.APLICADA
    importacion.aplicada_en = timezone.now()
    importacion.resumen = {**importacion.resumen, "creados": len(creados)}
    importacion.save()
    return creados
