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
    if not isinstance(nombre, str) or not nombre.strip():
        raise PendienteEvento("El evento no contiene un nombre de AOP válido.")
    clave = normalizar(nombre)
    return AOP.objects.filter(clave=clave, eliminado=False).first() or AOP.objects.create(nombre=nombre)


def _relaciones_aop(aop, campos):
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
        aop.municipios.set(municipios)
    for campo, atributo in (("representante", "representante"), ("consultor", "consultor")):
        if campo in campos:
            setattr(aop, atributo, _persona(campos[campo]))
    if "telefono" in campos or "correo" in campos:
        contacto = aop.consultor or aop.representante
        if contacto:
            if "telefono" in campos:
                contacto.telefono = campos["telefono"] or ""
            if "correo" in campos:
                contacto.correo = campos["correo"] or ""
            contacto.save(update_fields=[campo for campo in ("telefono", "correo") if campo in campos])
    aop.save()


def _asignar(tramite, campos, *, crear=False):
    campos = dict(campos)
    if "aop" in campos:
        tramite.aop = _aop(campos.pop("aop"))
    elif crear:
        raise PendienteEvento("No se puede crear el trámite hasta recibir el campo AOP.")

    aop_campos = {campo: campos.pop(campo) for campo in ("municipios", "representante", "consultor", "telefono", "correo")
                  if campo in campos}
    if aop_campos:
        _relaciones_aop(tramite.aop, aop_campos)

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
        _asignar(tramite, evento["despues"], crear=True)
        tramite.save(registrar_intercambio=False)
        _estado(recibido, "APLICADO")
        return

    if tramite is None:
        raise PendienteEvento("El trámite aún no llegó; se reintentará al recibir su creación.")
    if tramite.eliminado:
        raise ConflictoEvento("El trámite está en la papelera y no se editará automáticamente.")
    actual = instantanea_tramite(tramite)
    antes = evento["antes"]
    divergentes = [campo for campo, valor in antes.items() if actual.get(campo) != valor]
    if divergentes:
        raise ConflictoEvento("El estado local difiere en: " + ", ".join(sorted(divergentes)) + ".")
    _asignar(tramite, evento["despues"])
    tramite.save(intercambio_actor=actor, intercambio_antes=actual, registrar_intercambio=False)
    _estado(recibido, "APLICADO")


def _procesar_evento(recibido, actor):
    try:
        # Si una referencia falta, se revierte cualquier cambio lateral (por ejemplo AOP/persona).
        with transaction.atomic():
            _aplicar_evento(recibido, actor)
    except PendienteEvento as error:
        _estado(recibido, "PENDIENTE", str(error))
    except ConflictoEvento as error:
        _estado(recibido, "CONFLICTO", str(error))


def _resumen(paquete):
    estados = {estado: paquete.eventos.filter(estado=estado).count() for estado, _ in EventoIntercambioRecibido.ESTADOS}
    return {"paquete_id": str(paquete.paquete_id), "eventos": paquete.eventos.count(), **{k.lower(): v for k, v in estados.items()}}


def aplicar_paquete(documento, *, usuario):
    """Persiste paquete y procesa eventos; repetirlo no vuelve a ejecutar eventos."""
    paquete_id = UUID(documento["paquete_id"])
    previo = PaqueteIntercambioRecibido.objects.filter(paquete_id=paquete_id).first()
    if previo:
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
    # Una edición recibida antes de su creación se intenta de nuevo cuando esta llega.
    ids = {evento["registro_id"] for evento in documento["eventos"] if evento["tipo"] == "CREADO"}
    for pendiente in EventoIntercambioRecibido.objects.filter(registro_id__in=ids, estado="PENDIENTE").order_by("recibido_en"):
        with transaction.atomic():
            _procesar_evento(pendiente, usuario)
    resultado = _resumen(paquete)
    resultado["eventos"] = len(documento["eventos"])
    resultado["duplicado"] = duplicados
    paquete.resultado = resultado
    paquete.save(update_fields=["resultado"])
    return resultado, False
