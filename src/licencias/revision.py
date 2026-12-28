"""
Revisor de datos (etapa 11.5, README de diseño §11.6): compara lo escrito en cada trámite con la
configuración del área y permite corregirlo de una vez.

- Listas (categoría / resultado, tipo de documento, tipo de ingreso): los trámites cuyo campo quedó
  vacío porque el texto escrito («OBS.», «cat4»…) no coincide con la configuración, agrupados por
  texto (sin mayúsculas, tildes ni signos) y con el valor configurado más parecido.
- Municipios: las partes de la celda que no son un municipio de la lista («Cbba», «Quillacolo»).
- Técnico y legal (texto libre): las variantes de un mismo nombre («J. Pérez», «JUAN PEREZ»).

Asignar crea una `Equivalencia` (así también se corrigen los trámites que lleguen después, en la
fila para pegar o en una importación) y corrige ya todos los trámites con ese texto, con historial
a nombre de quien lo hizo. Nada se adivina: el área decide.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from simple_history.utils import bulk_update_with_history

from core.texto import normalizar, similitud
from territorio.models import Municipio

from . import alertas, carga
from .edicion import _anio_de_numeracion
from .eventos import registrar_cambios
from .models import AOP, Categoria, Equivalencia, TipoDocumentoAmbiental, TipoIngreso, Tramite

LISTAS = {
    "categoria": ("Categoría / resultado", Categoria),
    "tipo_documento": ("Tipo de documento", TipoDocumentoAmbiental),
    "tipo_ingreso": ("Tipo de ingreso", TipoIngreso),
}
TEXTOS = {"tecnico": "Técnico", "legal": "Legal"}
SECCIONES = ([(k, v[0]) for k, v in LISTAS.items()] + [("municipio", "Municipio")]
             + list(TEXTOS.items()) + [("controles", "Otros controles")])
MOTIVO = "Revisor de datos"


@dataclass
class Grupo:
    clave: str                 # texto normalizado (lo que se guarda en la equivalencia)
    formas: Counter            # cómo se escribió y cuántas veces
    coincide: object = None    # valor configurado que ya coincide (se agregó después de la carga)
    sugerencias: list = field(default_factory=list)

    @property
    def muestra(self):
        return self.formas.most_common(1)[0][0]

    @property
    def cantidad(self):
        return sum(self.formas.values())

    @property
    def variantes(self):
        return [f for f, _ in self.formas.most_common()[1:6]]


def _texto(original, campo):
    return " ".join(str((original or {}).get(campo) or "").split())


# ---------------------------------------------------------------- listas


def _candidatos_lista(campo, ctx):
    """(id, texto escrito) de los trámites con la lista vacía y un texto que no se pudo asignar."""
    filas = Tramite.objects.filter(**{f"{campo}__isnull": True}).values_list("id", "texto_original", "tipo_ingreso_id")
    for pk, original, tipo_ingreso in filas:
        t = _texto(original, campo)
        # Al importar, un tipo de ingreso escrito en la columna de categoría se movió a su campo: no es pendiente.
        if not t or (campo == "categoria" and tipo_ingreso and ctx.de_lista("tipo_ingreso", t)):
            continue
        yield pk, t


def pendientes_lista(campo, ctx=None):
    ctx = ctx or carga.Contexto()
    grupos = {}
    for _, t in _candidatos_lista(campo, ctx):
        clave = normalizar(t)
        if clave:
            grupos.setdefault(clave, Grupo(clave, Counter())).formas[t] += 1
    activos = [x for x in ctx.listas[campo] if x.activo]
    por_nombre = {x.nombre: x for x in activos}
    for g in grupos.values():
        g.coincide = ctx.de_lista(campo, g.muestra)
        if not g.coincide:
            g.sugerencias = [por_nombre[n] for n in ctx.sugerir(g.muestra, list(por_nombre))]
    return sorted(grupos.values(), key=lambda g: (-g.cantidad, g.clave))


def _aplicar_lista(campo, clave, valor, usuario, ctx):
    ids = [pk for pk, t in _candidatos_lista(campo, ctx) if normalizar(t) == clave]
    tramites = list(Tramite.objects.filter(pk__in=ids))
    for t in tramites:
        setattr(t, campo, valor)
    if tramites:
        with registrar_cambios(ids, usuario):
            bulk_update_with_history(tramites, Tramite, [campo], batch_size=500, default_user=usuario,
                                     default_change_reason=MOTIVO)
        alertas.invalidar()  # la carga en bloque no dispara las señales
    return len(tramites)


@transaction.atomic
def asignar_lista(campo, clave, valor, usuario):
    """Texto → valor configurado: equivalencia para lo que llegue después + corrige los trámites de ahora."""
    Equivalencia.objects.update_or_create(campo=campo, texto=clave, defaults={"valor_id": valor.pk, "valor_texto": ""})
    return _aplicar_lista(campo, clave, valor, usuario, carga.Contexto())


@transaction.atomic
def agregar_a_lista(campo, clave, nombre, usuario):
    """Agrega el texto a la configuración como valor nuevo y le asigna sus trámites. ValidationError si ya existe."""
    modelo = LISTAS[campo][1]
    valor = modelo(nombre=nombre)
    valor.full_clean()
    valor.save()
    return valor, asignar_lista(campo, clave, valor, usuario)


@transaction.atomic
def asignar_coincidentes(campo, usuario):
    """Textos que ya coinciden con un valor configurado (agregado en Configuración después de la carga)."""
    ctx = carga.Contexto()
    total = 0
    for g in pendientes_lista(campo, ctx):
        if g.coincide:
            total += _aplicar_lista(campo, g.clave, g.coincide, usuario, ctx)
    return total


# ---------------------------------------------------------------- municipios


def _candidatos_municipio(ctx):
    """(trámite, aop, parte escrita) de las partes de la celda que no son un municipio de la lista."""
    for pk, aop, original in Tramite.objects.values_list("id", "aop_id", "texto_original"):
        for parte in carga.partes_municipios(_texto(original, "municipios")):
            if not ctx.municipio(parte):
                yield pk, aop, parte


def pendientes_municipio(ctx=None):
    ctx = ctx or carga.Contexto()
    grupos = {}
    for _, _, parte in _candidatos_municipio(ctx):
        clave = normalizar(parte)
        if clave:
            grupos.setdefault(clave, Grupo(clave, Counter())).formas[parte] += 1
    nombres = {m.nombre: m for m in ctx.municipios.values()}
    for g in grupos.values():
        g.sugerencias = [nombres[n] for n in ctx.sugerir(g.muestra, list(nombres))]
    return sorted(grupos.values(), key=lambda g: (-g.cantidad, g.clave))


@transaction.atomic
def asignar_municipio(clave, municipio, usuario):
    """«Cbba» → Cochabamba: equivalencia + el municipio se agrega a las AOP de esos trámites. Devuelve cuántas AOP."""
    ctx = carga.Contexto()
    aops = {aop for _, aop, parte in _candidatos_municipio(ctx) if normalizar(parte) == clave}
    Equivalencia.objects.update_or_create(campo="municipio", texto=clave,
                                          defaults={"valor_id": municipio.pk, "valor_texto": ""})
    with registrar_cambios(Tramite.objects.filter(aop_id__in=aops).values_list("pk", flat=True), usuario):
        for aop in AOP.objects.filter(pk__in=aops).exclude(municipios=municipio):
            aop._history_user = usuario
            aop.municipios.add(municipio)
    return len(aops)


# ---------------------------------------------------------------- técnico y legal (texto libre)


def pendientes_texto(campo):
    """Cada forma de escribir el nombre, con la forma más usada a la que se parece (si la hay)."""
    cuentas = Counter(t for t in Tramite.objects.exclude(**{campo: ""}).values_list(campo, flat=True))
    grupos = {}
    for valor, n in cuentas.items():
        grupos.setdefault(normalizar(valor), Grupo(normalizar(valor), Counter())).formas[valor] += n
    lista = sorted(grupos.values(), key=lambda g: -g.cantidad)
    for g in lista:
        # Sugerencia: otro nombre más usado que se le parece («J PEREZ» → «JUAN PEREZ»).
        g.sugerencias = [o.muestra for o in lista if o.cantidad > g.cantidad and o.clave != g.clave
                         and (similitud(g.clave, o.clave) >= 0.8 or _abreviatura(g.clave, o.clave))][:3]
    # Primero los que tienen variantes o un parecido más usado (lo que hay que revisar), después el resto.
    return sorted(lista, key=lambda g: (not (g.sugerencias or len(g.formas) > 1), -g.cantidad, g.clave))


def _abreviatura(corto, largo):
    """«j perez» dentro de «juan perez»: cada palabra del corto es el inicio de una palabra del largo, en orden."""
    palabras = iter(largo.split())
    partes = corto.split()
    return len(partes) > 1 and all(any(p2.startswith(p) for p2 in palabras) for p in partes)


@transaction.atomic
def unificar_texto(campo, clave, nuevo, usuario):
    """Todas las formas de `clave` pasan a escribirse `nuevo` (y lo que llegue después también)."""
    nuevo = " ".join(nuevo.split())
    if not nuevo:
        raise ValidationError("Escriba el nombre.")
    largo = Tramite._meta.get_field(campo).max_length
    nuevo = nuevo[:largo]
    Equivalencia.objects.update_or_create(campo=campo, texto=clave, defaults={"valor_texto": nuevo, "valor_id": None})
    ids = [pk for pk, valor in Tramite.objects.exclude(**{campo: ""}).exclude(**{campo: nuevo}).values_list("id", campo)
           if normalizar(valor) == clave]
    tramites = list(Tramite.objects.filter(pk__in=ids))
    for t in tramites:
        setattr(t, campo, nuevo)
    if tramites:
        with registrar_cambios(ids, usuario):
            bulk_update_with_history(tramites, Tramite, [campo], batch_size=500, default_user=usuario,
                                     default_change_reason=MOTIVO)
    return len(tramites)


# ---------------------------------------------------------------- otros controles


def controles(hoy=None, limite=30):
    """Lo que no es una lista: categorías sin días, números de folder repetidos, fechas dudosas."""
    hoy = hoy or date.today()
    vigentes = Tramite.objects.filter(eliminado=False)
    sin_dias = [(c, c.tramites.filter(eliminado=False).count())
                for c in Categoria.objects.filter(activo=True, dias__isnull=True, es_final=False)]

    # Mismo número en la misma pestaña y el mismo año de numeración (la numeración vuelve a 1 cada año).
    por_numero = {}
    for t in vigentes.exclude(numero="").select_related("tipo_documento", "aop").only(
            "id", "numero", "fecha_presentacion", "creado_en", "texto_original", "tipo_documento__es_consulta_categoria",
            "aop__nombre"):
        consulta = bool(t.tipo_documento_id and t.tipo_documento.es_consulta_categoria)
        por_numero.setdefault((consulta, _anio_de_numeracion(t), t.numero.strip().lower()), []).append(t)
    repetidos = sorted(((k, v) for k, v in por_numero.items() if len(v) > 1), key=lambda kv: (-(kv[0][1] or 0), kv[0][2]))

    futuras = list(vigentes.filter(fecha_presentacion__gt=hoy).select_related("aop").order_by("-fecha_presentacion"))
    futuras += list(vigentes.filter(fecha_resultado__gt=hoy).exclude(fecha_presentacion__gt=hoy)
                    .select_related("aop").order_by("-fecha_resultado"))

    mes_distinto = []
    for t in vigentes.exclude(fecha_presentacion=None).select_related("aop").only(
            "id", "numero", "fecha_presentacion", "texto_original", "aop__nombre"):
        mes = _texto(t.texto_original, "mes")
        if mes.isdigit() and int(mes) != t.fecha_presentacion.month:
            mes_distinto.append((t, int(mes)))

    return {
        "sin_dias": sin_dias,
        "repetidos": {"grupos": len(repetidos), "tramites": sum(len(v) for _, v in repetidos),
                      "lista": [{"anio": k[1], "numero": v[0].numero, "pestana": "Consultas" if k[0] else "Trámites",
                                 "tramites": v} for k, v in repetidos[:limite]]},
        "futuras": {"total": len(futuras), "lista": futuras[:limite]},
        "mes_distinto": {"total": len(mes_distinto), "lista": mes_distinto[:limite]},
    }


# ---------------------------------------------------------------- resumen (comando y contador)


def resumen():
    ctx = carga.Contexto()
    datos = {}
    for campo in LISTAS:
        grupos = pendientes_lista(campo, ctx)
        datos[campo] = {"textos": len(grupos), "tramites": sum(g.cantidad for g in grupos),
                        "ya_coinciden": sum(g.cantidad for g in grupos if g.coincide), "grupos": grupos}
    grupos = pendientes_municipio(ctx)
    datos["municipio"] = {"textos": len(grupos), "tramites": sum(g.cantidad for g in grupos), "grupos": grupos}
    return datos


def municipio_por_id(pk):
    return Municipio.objects.filter(pk=pk).first()
