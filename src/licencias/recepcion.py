"""Aplicación idempotente de paquetes entrantes y conservación de conflictos."""

from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from core.models import Persona
from core.texto import normalizar
from proyectos.models import Proyecto
from territorio.models import Municipio

from .eventos import instantanea_tramite
from .models import (AOP, Categoria, EventoIntercambioRecibido, PaqueteIntercambioRecibido, TipoDocumentoAmbiental,
                     TipoIngreso, Tramite)


class PendienteEvento(Exception):
    pass


class ConflictoEvento(Exception):
    pass


def _catalogo(modelo, nombre, etiqueta):
    if nombre in (None, ""):
        return None
    if not isinstance(nombre, str):
        raise ConflictoEvento(f"{etiqueta} debe ser texto.")
    valor = modelo.objects.filter(clave=normalizar(nombre)).first()
    if valor is None:
        raise PendienteEvento(f"No existe el valor de catálogo {etiqueta}: {nombre}.")
    return valor


def _persona(nombre):
    if nombre in (None, ""):
        return None
    if not isinstance(nombre, str):
        raise ConflictoEvento("Representante y consultor deben ser texto.")
    return Persona.objects.filter(nombre__iexact=nombre.strip()).order_by("id").first() or Persona.objects.create(nombre=nombre)


def _aop(nombre):
    """(AOP con ese nombre, True si hubo que crearla)."""
    if not isinstance(nombre, str) or not nombre.strip():
        raise PendienteEvento("El evento no contiene un nombre de AOP válido.")
    aop = AOP.objects.filter(clave=normalizar(nombre), eliminado=False).first()
    return (aop, False) if aop else (AOP.objects.create(nombre=nombre), True)


def _mismo_nombre(persona, nombre):
    return bool(persona and isinstance(nombre, str) and normalizar(persona.nombre) == normalizar(nombre))


def _relaciones_aop(aop, campos, *, conservar, solo_completar):
    """Aplica los datos de la AOP y devuelve los que llegaron distintos y no se tocaron.

    `conservar`: la AOP ya existía y el trámite recién se une a ella; lo que tiene no se borra ni se reemplaza.
    `solo_completar`: el contacto puede ser otra persona; su teléfono y correo solo se llenan si están vacíos.
    """
    distintos = []
    if "municipios" in campos:
        nombres = campos["municipios"]
        if not isinstance(nombres, list) or not all(isinstance(nombre, str) for nombre in nombres):
            raise ConflictoEvento("municipios debe ser una lista de nombres.")
        municipios = []
        for nombre in nombres:
            municipio = Municipio.objects.filter(nombre__iexact=nombre.strip()).first()
            if municipio is None:
                raise PendienteEvento(f"No existe el municipio {nombre} en esta instalación.")
            municipios.append(municipio)
        actuales = set(aop.municipios.all()) if conservar else set()
        if not actuales:
            aop.municipios.set(municipios)
        elif municipios and set(municipios) != actuales:
            distintos.append("municipios")
    for campo in ("representante", "consultor"):
        if campo in campos:
            actual = getattr(aop, campo) if conservar else None
            if actual is None:
                setattr(aop, campo, _persona(campos[campo]))
            elif campos[campo] and not _mismo_nombre(actual, campos[campo]):
                distintos.append(campo)
    # Como en el formulario: el teléfono es del consultor (o del representante) y el correo, del representante.
    llega_contacto = campos.get("consultor") or campos.get("representante")
    for campo, persona, nombre in (("telefono", aop.consultor or aop.representante, llega_contacto),
                                   ("correo", aop.representante, campos.get("representante"))):
        if campo not in campos or not persona or (conservar and not _mismo_nombre(persona, nombre)):
            continue
        nuevo, previo = campos[campo] or "", getattr(persona, campo)
        if nuevo == previo:
            continue
        if solo_completar and previo:
            if nuevo:
                distintos.append(campo)
            continue
        setattr(persona, campo, nuevo)
        persona.save(update_fields=[campo])
    aop.save()
    return distintos


def _asignar(tramite, campos, *, crear=False):
    campos = dict(campos)
    conservar, se_une = False, crear
    if "aop" in campos:
        anterior = tramite.aop if tramite.aop_id else None
        aop, nueva = _aop(campos.pop("aop"))
        se_une = anterior is None or anterior.pk != aop.pk
        conservar = se_une and not nueva
        if nueva and anterior:
            # Cambio de nombre o paso a una AOP nueva: solo viaja lo que cambió; lo demás es lo que ya tenía.
            aop.representante, aop.consultor = anterior.representante, anterior.consultor
            aop.save()
            aop.municipios.set(anterior.municipios.all())
        tramite.aop = aop
    elif crear:
        raise PendienteEvento("No se puede crear el trámite hasta recibir el campo AOP.")

    aop_campos = {campo: campos.pop(campo) for campo in ("municipios", "representante", "consultor", "telefono", "correo")
                  if campo in campos}
    distintos = []
    if aop_campos:
        solo_completar = se_une or bool({"representante", "consultor"} & set(aop_campos))
        distintos = _relaciones_aop(tramite.aop, aop_campos, conservar=conservar, solo_completar=solo_completar)

    for campo, modelo in (("tipo_documento", TipoDocumentoAmbiental), ("tipo_ingreso", TipoIngreso), ("categoria", Categoria)):
        if campo in campos:
            setattr(tramite, campo, _catalogo(modelo, campos.pop(campo), campo))
    if "proyecto" in campos:
        codigo = campos.pop("proyecto")
        if codigo in (None, ""):
            tramite.proyecto = None
        elif not isinstance(codigo, str):
            raise ConflictoEvento("proyecto debe ser un código de texto.")
        else:
            tramite.proyecto = Proyecto.objects.vigentes().filter(codigo__iexact=codigo.strip()).first()
            if tramite.proyecto is None:
                raise PendienteEvento(f"No existe el proyecto con código {codigo}.")

    fechas = {"fecha_presentacion", "fecha_resultado", "fecha_recepcion"}
    booleanos = {"entregado"}
    texto = {"numero", "numero_asignado", "gestion_documento", "tecnico", "legal", "nro_recepcion", "observaciones"}
    permitidos = fechas | booleanos | texto
    desconocidos = set(campos) - permitidos
    if desconocidos:
        raise ConflictoEvento(f"Campos no aplicables: {', '.join(sorted(desconocidos))}.")
    for campo, valor in campos.items():
        if campo in fechas:
            try:
                valor = date.fromisoformat(valor) if isinstance(valor, str) else (None if valor is None else date.min)
            except ValueError as error:
                raise ConflictoEvento(f"{campo} no contiene una fecha ISO válida.") from error
            if valor == date.min:
                raise ConflictoEvento(f"{campo} no contiene una fecha ISO válida.")
        elif campo in booleanos and not isinstance(valor, bool):
            raise ConflictoEvento(f"{campo} debe ser verdadero o falso.")
        elif campo in texto and not isinstance(valor, str):
            raise ConflictoEvento(f"{campo} debe ser texto.")
        setattr(tramite, campo, valor)
    if not distintos:
        return ""
    return "Se conservaron los datos locales; llegaron distintos: " + ", ".join(distintos) + "."


def _estado(recibido, estado, detalle=""):
    recibido.estado = estado
    recibido.detalle = detalle
    recibido.resuelto_en = timezone.now() if estado == "APLICADO" else None
    recibido.save(update_fields=["estado", "detalle", "resuelto_en"])


def _aplicar_evento(recibido, actor):
    evento = recibido.contenido
    tipo = evento["tipo"]
    tramite = Tramite.objects.filter(intercambio_id=recibido.registro_id).first()
    if tipo == "CREADO":
        if tramite:
            estado = instantanea_tramite(tramite)
            esperado = evento["despues"]
            if all(estado.get(campo) == valor for campo, valor in esperado.items()):
                _estado(recibido, "APLICADO", "El registro global ya existía con esos valores.")
            else:
                _estado(recibido, "CONFLICTO", "Ya existe el UUID global con valores distintos.")
            return
        tramite = Tramite(intercambio_id=recibido.registro_id)
        nota = _asignar(tramite, evento["despues"], crear=True)
        tramite.save(registrar_intercambio=False)
        _estado(recibido, "APLICADO", nota)
        return

    if tramite is None:
        raise PendienteEvento("El trámite aún no llegó; se reintentará al recibir su creación.")
    if tramite.eliminado:
        raise ConflictoEvento("El trámite está en la papelera y no se editará automáticamente.")
    actual = instantanea_tramite(tramite)
    antes = evento["antes"]
    # Si ya tiene el valor nuevo no hay conflicto (p. ej. otro trámite de la misma AOP ya lo trajo).
    divergentes = [campo for campo, valor in antes.items()
                   if actual.get(campo) not in (valor, evento["despues"].get(campo))]
    if divergentes:
        raise ConflictoEvento("El estado local difiere en: " + ", ".join(sorted(divergentes)) + ".")
    nota = _asignar(tramite, evento["despues"])
    tramite.save(intercambio_actor=actor, intercambio_antes=actual, registrar_intercambio=False)
    _estado(recibido, "APLICADO", nota)


def _procesar_evento(recibido, actor):
    try:
        # Si una referencia falta, se revierte cualquier cambio lateral (por ejemplo AOP/persona).
        with transaction.atomic():
            _aplicar_evento(recibido, actor)
    except PendienteEvento as error:
        _estado(recibido, "PENDIENTE", str(error))
    except ConflictoEvento as error:
        _estado(recibido, "CONFLICTO", str(error))


def _reintentar_pendientes(actor):
    """Lo que esperaba un alta o un valor de catálogo se vuelve a probar en cada importación."""
    for pendiente in EventoIntercambioRecibido.objects.filter(estado="PENDIENTE").order_by("recibido_en", "id"):
        try:
            with transaction.atomic():
                _procesar_evento(pendiente, actor)
        except Exception as error:
            _estado(pendiente, "CONFLICTO", f"No se pudo aplicar el evento: {error}")


def _resumen(paquete):
    estados = {estado: paquete.eventos.filter(estado=estado).count() for estado, _ in EventoIntercambioRecibido.ESTADOS}
    return {"paquete_id": str(paquete.paquete_id), "eventos": paquete.eventos.count(), **{k.lower(): v for k, v in estados.items()}}


def aplicar_paquete(documento, *, usuario):
    """Persiste paquete y procesa eventos; repetirlo no vuelve a ejecutar eventos."""
    paquete_id = UUID(documento["paquete_id"])
    previo = PaqueteIntercambioRecibido.objects.filter(paquete_id=paquete_id).first()
    if previo:
        _reintentar_pendientes(usuario)
        return _resumen(previo), True
    origen = documento["origen"]
    acciones = {evento["tipo"] for evento in documento["eventos"]}
    operacion = "EDITAR" if "EDITADO" in acciones else "CREAR"
    with transaction.atomic():
        paquete = PaqueteIntercambioRecibido.objects.create(
            paquete_id=paquete_id,
            instancia_origen=origen["instancia_id"],
            sede_origen=origen["sede"],
            operacion=operacion,
            importado_por=usuario,
            resultado={},
        )
    duplicados = 0
    for evento in documento["eventos"]:
        try:
            with transaction.atomic():
                recibido, creado = EventoIntercambioRecibido.objects.get_or_create(
                    evento_id=evento["evento_id"],
                    defaults={"paquete": paquete, "registro_id": evento["registro_id"],
                              "estado": "PENDIENTE", "contenido": evento},
                )
                if creado:
                    _procesar_evento(recibido, usuario)
                else:
                    duplicados += 1
        except Exception as error:
            # El resultado por evento se conserva y el resto del paquete puede seguir.
            recibido, _ = EventoIntercambioRecibido.objects.get_or_create(
                evento_id=evento["evento_id"],
                defaults={"paquete": paquete, "registro_id": evento["registro_id"],
                          "estado": "CONFLICTO", "contenido": evento},
            )
            _estado(recibido, "CONFLICTO", f"No se pudo aplicar el evento: {error}")
    _reintentar_pendientes(usuario)
    resultado = _resumen(paquete)
    resultado["eventos"] = len(documento["eventos"])
    resultado["duplicado"] = duplicados
    paquete.resultado = resultado
    paquete.save(update_fields=["resultado"])
    return resultado, False
