"""
Ingreso de trámites por pegado (fila tipo Excel sobre la tabla, 11.4) e importación de planillas
del Administrador de licencias (11.5). Ambos usan `carga.py` y quedan como importaciones reversibles.
"""

import io
import json
import logging
import threading
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import close_old_connections, connection
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from core import alcance
from core.archivos import validar_contenido
from core.texto import normalizar
from importador.models import Importacion
from importador.reversion import revertir

from . import carga, tabla
from .models import Tramite

log = logging.getLogger(__name__)

DESTINOS = {"tramites": "Trámites (IRAP)", "consultas": "Consultas de categoría"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_FILAS_PEGADO = 200


def _puede_pegar(usuario):
    if not (alcance.ve_licencias(usuario) and usuario.has_perm("licencias.add_tramite")):
        raise PermissionDenied


def _solo_administrador(usuario):
    if not alcance.administra_licencias(usuario):
        raise PermissionDenied


# ---------------------------------------------------------------- fila «Pegar desde Excel» (sobre la tabla)


def _leer_pegado(request):
    """{destino, filas: [{campo: valor}], aops: {índice: id elegido | 0 = nueva}}."""
    try:
        cuerpo = json.loads(request.body or b"{}")
    except ValueError:
        cuerpo = {}
    destino = cuerpo.get("destino") if cuerpo.get("destino") in DESTINOS else "tramites"
    columnas = set(carga.FILA_PEGAR[destino])
    filas = []
    for fila in (cuerpo.get("filas") or [])[:MAX_FILAS_PEGADO]:
        if isinstance(fila, dict):
            limpia = {k: str(v)[:2000] for k, v in fila.items() if k in columnas and v not in (None, "")}
            if limpia:
                filas.append(limpia)
    elegidas = {}
    for i, valor in (cuerpo.get("aops") or {}).items():
        try:
            elegidas[int(i)] = int(valor)
        except (TypeError, ValueError):
            continue
    return destino, filas, elegidas


def _convertir(destino, filas, elegidas):
    ctx = carga.Contexto()
    return [carga.convertir_fila(i + 1, fila, destino, ctx, elegidas.get(i)) for i, fila in enumerate(filas)]


@login_required
@require_POST
def pegar_revisar(request):
    """Revisa las filas pegadas sin guardar: errores (rojo), avisos y sugerencias (amarillo)."""
    _puede_pegar(request.user)
    destino, filas, elegidas = _leer_pegado(request)
    convertidas = _convertir(destino, filas, elegidas)
    return JsonResponse({"filas": [f.como_dict() for f in convertidas], "siguiente": carga.siguiente_numero(destino)})


@login_required
@require_POST
def pegar_guardar(request):
    _puede_pegar(request.user)
    destino, filas, elegidas = _leer_pegado(request)
    if not filas:
        return JsonResponse({"error": "No hay filas con datos."}, status=400)
    convertidas = _convertir(destino, filas, elegidas)
    if any(f.errores for f in convertidas):
        return JsonResponse({"error": "Corrija las celdas en rojo.", "filas": [f.como_dict() for f in convertidas]},
                            status=400)
    pendientes = [f for f in convertidas if f.parecidas and f.aop is None]
    if pendientes:
        return JsonResponse({"error": "Indique si la AOP es una de las parecidas o una nueva.",
                             "filas": [f.como_dict() for f in convertidas]}, status=400)
    # Lo pegado queda guardado como archivo de la importación (se puede revertir desde Importar).
    columnas = carga.FILA_PEGAR[destino]
    texto = "\t".join(carga.TITULO[c] for c in columnas) + "\n" + "\n".join(
        "\t".join(str(f.get(c, "")).replace("\t", " ").replace("\n", " ") for c in columnas) for f in filas)
    ahora = timezone.localtime()
    importacion = Importacion(tipo=Importacion.TABULAR, destino=f"licencias:{destino}", usuario=request.user,
                              nombre_archivo=f"pegado {ahora:%d-%m-%Y %H.%M}.tsv",
                              opciones={"origen": "pegado", "destino": destino}, resumen={"filas": len(filas)})
    importacion.archivo.save(f"licencias-pegado-{ahora:%Y%m%d-%H%M%S}.tsv", ContentFile(texto.encode("utf-8")), save=False)
    importacion.save()
    creados = carga.guardar(convertidas, destino, request.user, importacion)
    avisos = sum(bool(f.avisos) for f in convertidas)
    messages.success(request, f"{len(creados)} trámite(s) registrado(s) en {DESTINOS[destino]}"
                              + (f"; {avisos} con datos por revisar (el texto original quedó guardado)." if avisos else "."))
    return JsonResponse({"creados": [t.pk for t in creados]})


# ---------------------------------------------------------------- importación de planillas (administrador)


def _hojas(importacion):
    importacion.archivo.open("rb")
    try:
        libro = load_workbook(io.BytesIO(importacion.archivo.read()), read_only=True, data_only=True)
    finally:
        importacion.archivo.close()
    return libro


def _leer_hoja(importacion):
    """(nombres de hojas, hoja elegida, fila de encabezados, encabezados, filas de datos [(n.º, [valores])])."""
    libro = _hojas(importacion)
    nombres = libro.sheetnames
    hoja = importacion.opciones.get("hoja") if importacion.opciones.get("hoja") in nombres else nombres[0]
    filas = [list(f) for f in libro[hoja].iter_rows(values_only=True)]
    libro.close()
    reconocidos = {s for _, sinonimos in carga.CAMPOS.values() for s in sinonimos} | set(carga.PLANILLA_ANTERIOR["irap"]) \
        | {normalizar(t) for t in carga.TITULO.values()}
    fila_enc = 0
    for i, fila in enumerate(filas[:20]):
        if sum(normalizar(c) in reconocidos for c in fila if c not in (None, "")) >= 3:
            fila_enc = i
            break
    encabezados = [str(c).strip() if c not in (None, "") else f"(columna {j + 1})" for j, c in enumerate(filas[fila_enc] if filas else [])]
    datos = [(n, fila) for n, fila in enumerate(filas[fila_enc + 1:], start=fila_enc + 2)
             if any(c not in (None, "") and str(c).strip() for c in fila)]
    return nombres, hoja, fila_enc + 1, encabezados, datos


class Existentes:
    """Claves de los trámites que ya están en la base, cargadas una vez por revisión (no una consulta por fila).
    Una fila «ya existe» si hay un trámite de la misma AOP con
      - la misma fecha de presentación y el mismo tipo de documento (o la misma fecha, si la fila no trae tipo), o
      - el mismo N.º de folder en el mismo año y la misma pestaña (es el ID de la planilla: «2158 - 2026»), o
      - si la fila no trae fecha ni año, el mismo N.º de folder en la misma pestaña (cualquier año)."""

    def __init__(self):
        self.fecha_tipo, self.fecha, self.folder, self.folder_sin_anio = set(), set(), set(), set()
        filas = Tramite.objects.filter(eliminado=False).values_list(
            "aop__clave", "fecha_presentacion", "tipo_documento_id", "numero", "texto_original__anio",
            "tipo_documento__es_consulta_categoria")
        for clave, fecha, tipo, numero, anio, consulta in filas:
            if fecha:
                self.fecha_tipo.add((clave, fecha, tipo))
                self.fecha.add((clave, fecha))
            anio = _anio(anio, fecha)
            if numero:
                self.folder_sin_anio.add((clave, numero.strip().lower(), bool(consulta)))
                if anio:
                    self.folder.add((clave, numero.strip().lower(), anio, bool(consulta)))

    def contiene(self, f, destino):
        d = f.datos
        clave = normalizar(d.get("aop_nombre", ""))
        fecha = d.get("fecha_presentacion")
        if fecha:
            tipo = d.get("tipo_documento")
            if ((clave, fecha, tipo.pk) in self.fecha_tipo) if tipo else ((clave, fecha) in self.fecha):
                return True
        anio = _anio(carga._entero(f.crudo.get("anio")), fecha)
        numero = (d.get("numero") or "").strip().lower()
        consulta = destino == "consultas" or bool(d.get("tipo_documento") and d["tipo_documento"].es_consulta_categoria)
        if not numero:
            return False
        return (clave, numero, anio, consulta) in self.folder if anio else (clave, numero, consulta) in self.folder_sin_anio


def _anio(anio, fecha):
    try:
        return int(anio) if anio else (fecha.year if fecha else None)
    except (TypeError, ValueError):
        return fecha.year if fecha else None


def _procesar(importacion):
    """Convierte todas las filas con el mapeo elegido. Devuelve (contexto para la página, filas para guardar)."""
    nombres, hoja, fila_enc, encabezados, datos = _leer_hoja(importacion)
    op = importacion.opciones
    planilla = carga.detectar_planilla(encabezados)
    mapeo = op.get("mapeo") if op.get("hoja") == hoja and len(op.get("mapeo") or []) == len(encabezados) else None
    mapeo = mapeo or carga.mapear_encabezados(encabezados, planilla)
    destino = op.get("destino") or ("consultas" if planilla == "consulta" else "tramites")
    omitir = op.get("omitir_duplicados", True)
    ctx = carga.Contexto()
    existentes = Existentes() if omitir else None
    validas, errores, duplicadas, con_avisos, muestra = [], [], 0, 0, []
    for n, fila in datos:
        crudo = {}
        for j, campo in enumerate(mapeo):
            if campo != "ignorar" and j < len(fila) and fila[j] not in (None, ""):
                crudo[campo] = fila[j]
        if not crudo:
            continue
        f = carga.convertir_fila(n, crudo, destino, ctx, aop_elegida=0, lote=True)  # en lote no se pregunta por parecidas
        if f.errores:
            errores.append((n, "; ".join(f"{carga.TITULO.get(k, k)}: {v}" for k, v in f.errores.items())))
            continue
        if existentes and existentes.contiene(f, destino):
            duplicadas += 1
            continue
        con_avisos += bool(f.avisos)
        validas.append(f)
        if len(muestra) < 15:
            muestra.append(f)
    contexto = {
        "hojas": nombres, "hoja": hoja, "fila_encabezados": fila_enc, "planilla": planilla, "destino": destino,
        "omitir": omitir, "columnas": [(j, e, mapeo[j], [str(fila[j]) for _, fila in datos[:3] if j < len(fila) and fila[j] not in (None, "")])
                                       for j, e in enumerate(encabezados)],
        "total": len(datos), "validas": len(validas), "errores": errores[:200], "n_errores": len(errores),
        "duplicadas": duplicadas, "con_avisos": con_avisos,
        "muestra": [(f.numero, f.datos, f.avisos) for f in muestra],
    }
    importacion.opciones = {**op, "hoja": hoja, "mapeo": mapeo, "destino": destino, "omitir_duplicados": omitir}
    importacion.resumen = {"filas": len(datos), "validas": len(validas), "errores": len(errores), "duplicadas": duplicadas}
    return contexto, validas


# ---------------------------------------------------------------- cargas grandes en segundo plano
# Una página web se corta a los 120 s (gunicorn) y el historial completo tarda unos minutos: las cargas grandes (y
# sus reversiones) siguen en un hilo del servidor y la página se actualiza sola hasta que terminan.

def lanzar(trabajo):
    """Corre `trabajo` en un hilo con su propia conexión a la base (en las pruebas se reemplaza por una llamada directa)."""
    def correr():
        close_old_connections()
        try:
            trabajo()
        finally:
            connection.close()
    threading.Thread(target=correr, daemon=True, name="licencias-carga").start()


def en_proceso(imp):
    """«importando» / «revirtiendo» si la carga está trabajando (si lleva más de 1 h se da por interrumpida)."""
    proceso = imp.opciones.get("en_proceso")
    if not proceso:
        return None
    inicio = datetime.fromisoformat(proceso["inicio"])
    return proceso["accion"] if timezone.now() - inicio < timedelta(hours=1) else None


def _otra_en_proceso(excepto=None):
    qs = _importaciones().filter(opciones__has_key="en_proceso")
    if excepto is not None:
        qs = qs.exclude(pk=excepto.pk)
    return next((i for i in qs if en_proceso(i)), None)


def _marcar(imp, accion):
    opciones = {**imp.opciones, "en_proceso": {"accion": accion, "inicio": timezone.now().isoformat()}}
    opciones.pop("error", None)
    imp.opciones = opciones
    imp.save(update_fields=["opciones"])


def _terminar(pk, error=None):
    imp = Importacion.objects.get(pk=pk)
    imp.opciones.pop("en_proceso", None)
    if error:
        imp.opciones["error"] = error
    imp.save(update_fields=["opciones"])


def _importar_en_segundo_plano(imp, validas, destino, usuario):
    _marcar(imp, "importando")

    def trabajo():
        try:
            carga.guardar(validas, destino, usuario, imp)
            _terminar(imp.pk)
        except Exception as e:  # la carga es atómica: si falla no queda nada a medias
            log.exception("Falló la importación %s", imp.pk)
            _terminar(imp.pk, f"No se pudo importar: {e}")
    lanzar(trabajo)


def _importaciones():
    return Importacion.objects.filter(destino__startswith="licencias").select_related("usuario").order_by("-creada_en")


@login_required
def importar(request):
    """Lista de cargas (pegados e importaciones, reversibles) y subida de una planilla nueva."""
    _solo_administrador(request.user)
    if request.method == "POST":
        archivo = request.FILES.get("archivo")
        if not archivo or not archivo.name.lower().endswith((".xlsx", ".xlsm")):
            messages.error(request, "Elija un archivo Excel (.xlsx). Si viene de Access, expórtelo a Excel.")
            return redirect("licencias:importar")
        if archivo.size > 20 * 1024 * 1024:
            messages.error(request, "El archivo pasa de 20 MB.")
            return redirect("licencias:importar")
        try:
            validar_contenido(archivo, ("xlsx", "xlsm"))
        except ValidationError as e:
            messages.error(request, e.messages[0])
            return redirect("licencias:importar")
        if request.POST.get("tipo") == "aprobadas":
            importacion = Importacion(tipo=Importacion.TABULAR, destino="licencias:aprobadas", usuario=request.user,
                                      nombre_archivo=archivo.name[:255], archivo=archivo, opciones={"origen": "aprobadas"})
            importacion.save()
            return redirect("licencias:aprobadas", importacion.pk)
        importacion = Importacion(tipo=Importacion.TABULAR, destino="licencias:planilla", usuario=request.user,
                                  nombre_archivo=archivo.name[:255], archivo=archivo, opciones={"origen": "planilla"})
        try:
            importacion.save()
            _hojas(importacion).close()
        except Exception:
            importacion.delete()
            messages.error(request, "No se pudo leer el Excel (¿está dañado o es otro formato?).")
            return redirect("licencias:importar")
        return redirect("licencias:importacion", importacion.pk)
    importaciones = list(_importaciones()[:50])
    for i in importaciones:
        i.proceso = en_proceso(i)
    return render(request, "licencias/importar.html", {"importaciones": importaciones, "destinos": DESTINOS,
                                                       "hay_proceso": any(i.proceso for i in importaciones)})


@login_required
def importacion(request, pk):
    """Paso 2: elegir hoja, revisar a qué campo va cada columna, ver errores y avisos, e importar."""
    _solo_administrador(request.user)
    imp = get_object_or_404(_importaciones(), pk=pk)
    if imp.destino == "licencias:aprobadas":
        return redirect("licencias:aprobadas", imp.pk)
    proceso = en_proceso(imp)
    if proceso or imp.estado != Importacion.PENDIENTE:
        if imp.opciones.get("error") and not proceso:
            messages.error(request, imp.opciones["error"])
        # Las hojas con datos de la planilla anterior primero (las demás son de configuración de esa app).
        hojas = sorted((h for h in _nombres_de_hojas(imp) if h != imp.opciones.get("hoja")),
                       key=lambda h: h not in ("IRAP", "Consulta_Categoria")) \
            if not proceso and imp.destino == "licencias:planilla" else []
        return render(request, "licencias/importacion.html", {"imp": imp, "terminada": True, "proceso": proceso,
                                                               "otras_hojas": hojas})
    if request.method == "POST":
        op = dict(imp.opciones)
        if request.POST.get("hoja") and request.POST["hoja"] != op.get("hoja"):
            op = {"origen": "planilla", "hoja": request.POST["hoja"]}  # otra hoja: se vuelve a detectar todo
        else:
            op["mapeo"] = [c if c in carga.CAMPOS else "ignorar" for c in request.POST.getlist("mapeo")]
            op["destino"] = request.POST.get("destino") if request.POST.get("destino") in DESTINOS else op.get("destino")
            op["omitir_duplicados"] = bool(request.POST.get("omitir_duplicados"))
        imp.opciones = op
        contexto, validas = _procesar(imp)
        imp.save()
        if "importar" in request.POST:
            otra = _otra_en_proceso(imp)
            if not validas:
                messages.error(request, "No hay filas para importar.")
            elif otra:
                messages.error(request, f"Espere: se está procesando «{otra.nombre_archivo}». Las cargas van de a una.")
            elif len(validas) > settings.LICENCIAS_SEGUNDO_PLANO_DESDE:
                _importar_en_segundo_plano(imp, validas, contexto["destino"], request.user)
                return redirect("licencias:importacion", imp.pk)
            else:
                creados = carga.guardar(validas, contexto["destino"], request.user, imp)
                messages.success(request, f"Importados {len(creados)} trámites de «{imp.nombre_archivo}». "
                                          "Se puede revertir desde la lista de importaciones.")
                return redirect("licencias:importar")
        return redirect("licencias:importacion", imp.pk)
    contexto, _ = _procesar(imp)
    imp.save()
    usados = [(k, t) for k, t in carga.TITULO.items()]
    return render(request, "licencias/importacion.html", {"imp": imp, "campos": usados, "destinos": DESTINOS, **contexto})


@login_required
@require_POST
def revertir_importacion(request, pk):
    _solo_administrador(request.user)
    imp = get_object_or_404(_importaciones(), pk=pk)
    otra = _otra_en_proceso()
    motivo = " ".join(request.POST.get("motivo", "").split())[:200]
    if not motivo:
        messages.error(request, "Escriba el motivo para revertir la carga (D41).")
        return redirect("licencias:importar")
    if imp.estado == Importacion.APLICADA and not otra:
        imp.opciones = {**(imp.opciones or {}), "reversion": {"motivo": motivo, "usuario": request.user.username,
                                                             "fecha": timezone.now().isoformat()}}
        imp.save(update_fields=["opciones"])
    if imp.estado != Importacion.APLICADA:
        messages.error(request, "Solo se puede revertir una carga aplicada.")
    elif otra:
        messages.error(request, f"Espere: se está procesando «{otra.nombre_archivo}». Las cargas van de a una.")
    elif imp.cambios.count() > settings.LICENCIAS_SEGUNDO_PLANO_DESDE:
        _marcar(imp, "revirtiendo")

        def trabajo():
            try:
                problemas = revertir(imp)
                _terminar(imp.pk, ("No se revirtió: " + " ".join(problemas[:5])) if problemas else None)
            except Exception as e:
                log.exception("Falló la reversión %s", imp.pk)
                _terminar(imp.pk, f"No se pudo revertir: {e}")
        lanzar(trabajo)
        messages.success(request, f"Revirtiendo «{imp.nombre_archivo}»: tarda unos minutos; la lista se actualiza sola.")
    else:
        problemas = revertir(imp)
        if problemas:
            messages.error(request, "No se revirtió: " + " ".join(problemas[:5]))
        else:
            messages.success(request, f"Carga «{imp.nombre_archivo}» revertida: se quitaron los trámites que había creado.")
    return redirect("licencias:importar")


def _nombres_de_hojas(imp):
    try:
        libro = _hojas(imp)
        nombres = libro.sheetnames
        libro.close()
        return nombres
    except Exception:
        return []


@login_required
@require_POST
def otra_hoja(request, pk):
    """Otra hoja del mismo archivo (p. ej. Consulta_Categoria después de IRAP) sin volver a subirlo."""
    _solo_administrador(request.user)
    imp = get_object_or_404(_importaciones().filter(destino="licencias:planilla"), pk=pk)
    hoja = request.POST.get("hoja", "")
    if hoja not in _nombres_de_hojas(imp):
        messages.error(request, "Elija una hoja del archivo.")
        return redirect("licencias:importar")
    imp.archivo.open("rb")
    try:
        contenido = imp.archivo.read()
    finally:
        imp.archivo.close()
    nombre = imp.nombre_archivo.split(" · ")[0]
    nueva = Importacion(tipo=Importacion.TABULAR, destino="licencias:planilla", usuario=request.user,
                        nombre_archivo=f"{nombre} · {hoja}"[:255], opciones={"origen": "planilla", "hoja": hoja})
    nueva.archivo.save(nombre, ContentFile(contenido), save=False)
    nueva.save()
    return redirect("licencias:importacion", nueva.pk)


@login_required
@require_POST
def descartar_importacion(request, pk):
    _solo_administrador(request.user)
    imp = get_object_or_404(_importaciones().filter(estado=Importacion.PENDIENTE), pk=pk)
    imp.archivo.delete(save=False)
    imp.delete()
    messages.success(request, "Importación descartada.")
    return redirect("licencias:importar")


@login_required
def descargar_todo(request):
    """Todos los trámites (las dos pestañas, sin la papelera) con todas las columnas, con los mismos
    encabezados que reconoce la importación."""
    _solo_administrador(request.user)
    libro = Workbook()
    libro.remove(libro.active)
    ctx = tabla.Contexto()
    columnas = [c for c, _ in tabla.COLUMNAS]
    for destino, titulo in DESTINOS.items():
        hoja = libro.create_sheet(titulo[:31])
        hoja.append([tabla.TITULOS[c] for c in columnas])
        for celda in hoja[1]:
            celda.font = Font(bold=True)
            celda.fill = PatternFill("solid", fgColor="D1E7DD")
        qs, _ = tabla.consulta(request.user, {"pestana": destino})
        for _, _, valores in tabla.filas(qs.order_by("id"), columnas, ctx):
            hoja.append(valores)
        for fila in hoja.iter_rows(min_row=2):
            for celda in fila:
                if isinstance(celda.value, date):
                    celda.number_format = "DD/MM/YYYY"
        hoja.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="licencias-todo-{date.today():%Y-%m-%d}.xlsx"'
    return respuesta


# ---------------------------------------------------------------- licencias aprobadas (D45)

def _analisis_aprobadas(imp):
    from . import aprobadas
    with imp.archivo.open("rb") as f:
        return aprobadas.analizar(aprobadas.leer(f))


def _excel_aprobadas(licencias, nombre):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Revisión"
    hoja.append(["Fila", "AOP (planilla)", "AOP en el sistema", "Código de licencia", "Tipo de licencia", "Fecha de emisión",
                 "Qué se hace", "Por revisar", "Qué revisar", "Latitud", "Longitud"])
    for c in hoja[1]:
        c.font = Font(bold=True)
    for x in licencias:
        hoja.append([x.fila, x.aop_nombre, f"#{x.aop.pk} {x.aop.nombre}" if x.aop else "", x.codigo, x.categoria,
                     x.fecha, x.accion, x.prioridad.capitalize(), x.motivos,
                     round(x.punto.y, 6) if x.punto else None, round(x.punto.x, 6) if x.punto else None])
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="revision_{nombre.rsplit(".", 1)[0][:80]}.xlsx"'
    return respuesta


@login_required
def aprobadas(request, pk):
    """Revisión e importación de la planilla de licencias aprobadas: qué se vincula, qué se crea y qué queda por revisar."""
    from . import aprobadas as modulo
    _solo_administrador(request.user)
    imp = get_object_or_404(_importaciones().filter(destino="licencias:aprobadas"), pk=pk)
    if imp.estado != Importacion.PENDIENTE:
        return render(request, "licencias/aprobadas.html", {"imp": imp, "resumen": imp.resumen})
    try:
        licencias = _analisis_aprobadas(imp)
    except modulo.PlanillaInvalida as e:
        imp.delete()
        messages.error(request, str(e))
        return redirect("licencias:importar")
    except Exception:
        log.exception("No se pudo leer la planilla de licencias aprobadas %s", imp.pk)
        imp.delete()
        messages.error(request, "No se pudo leer el Excel (¿está dañado o es otro formato?).")
        return redirect("licencias:importar")
    if request.method == "POST":
        if request.POST.get("accion") == "descartar":
            imp.archivo.delete(save=False)
            imp.delete()
            messages.info(request, "Se descartó la planilla.")
            return redirect("licencias:importar")
        creados, actualizados = modulo.guardar(licencias, request.user, imp)
        messages.success(request, f"Licencias importadas: {creados} trámites nuevos y {actualizados} completados.")
        return redirect("licencias:aprobadas", imp.pk)
    if request.GET.get("excel"):
        return _excel_aprobadas(licencias, imp.nombre_archivo)
    filtro = request.GET.get("ver", "")
    filas = [x for x in licencias if not filtro or x.prioridad == filtro or (filtro == "ok" and not x.revisar)]
    return render(request, "licencias/aprobadas.html", {"imp": imp, "resumen": modulo.resumen(licencias),
                                                        "licencias": filas, "ver": filtro})
