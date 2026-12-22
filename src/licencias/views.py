"""Páginas del módulo de licencias (sin mapa, D31)."""

import io
from datetime import date
from pathlib import Path

from django import forms
from django.contrib.auth.models import Group
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import ProtectedError
from django.core.paginator import Paginator
from django.forms import modelformset_factory
from django.http import FileResponse, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from core import alcance

from territorio.models import Municipio

from . import alertas as calculo, carga, revision, tabla
from .models import (COLUMNAS, Categoria, ConfiguracionLicencias, Feriado, PerfilIntercambioLicencias,
                     TipoDocumentoAmbiental, TipoIngreso, Tramite)

POR_PAGINA = 50
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _solo_licencias(usuario):
    if not alcance.ve_licencias(usuario):
        raise PermissionDenied


def _solo_administrador(usuario):
    if not alcance.administra_licencias(usuario):
        raise PermissionDenied


def _fecha(campo, **kwargs):
    formulario = campo.formfield(**kwargs)
    if isinstance(formulario, forms.DateField):
        formulario.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    return formulario


def _mostrar(valor):
    if valor is None:
        return ""
    if isinstance(valor, date):
        return f"{valor:%d/%m/%Y}"
    return valor


def _parametros_sin(request, *claves):
    """La URL actual sin algunas claves (para armar enlaces de orden y de página)."""
    datos = request.GET.copy()
    for clave in claves:
        datos.pop(clave, None)
    return datos.urlencode()


@login_required
def inicio(request):
    """Tabla principal de trámites (etapa 11.2)."""
    usuario = request.user
    _solo_licencias(usuario)
    qs, pestana = tabla.consulta(usuario, request.GET)
    pagina = Paginator(qs, POR_PAGINA).get_page(request.GET.get("pagina"))
    columnas = tabla.columnas_visibles(usuario)
    ctx = tabla.Contexto()
    permitidas = tabla.columnas_permitidas(usuario)
    vigentes = Tramite.objects.filter(eliminado=False)
    cantidades = {"tramites": vigentes.exclude(tipo_documento__es_consulta_categoria=True).count(),
                  "consultas": vigentes.filter(tipo_documento__es_consulta_categoria=True).count(),
                  "papelera": Tramite.objects.filter(eliminado=True).count()}
    pestanas = [(clave, nombre, cantidades[clave]) for clave, nombre in tabla.PESTANAS
                if clave != "papelera" or alcance.administra_licencias(usuario)]
    orden = request.GET.get("orden", "")
    return render(request, "licencias/tabla.html", {
        "pestanas": pestanas, "pestana": pestana, "pagina": pagina, "total": pagina.paginator.count,
        "encabezados": [(c, tabla.TITULOS[c], c in tabla.ORDEN) for c in columnas],
        "filas": [(t, estado, [_mostrar(v) for v in valores]) for t, estado, valores in tabla.filas(pagina.object_list, columnas, ctx)],
        "orden": orden, "orden_campo": orden.lstrip("-"), "orden_desc": orden.startswith("-"),
        "sin_orden": _parametros_sin(request, "orden", "pagina"), "sin_pagina": _parametros_sin(request, "pagina"),
        "parametros": request.GET.urlencode(),
        "columnas_permitidas": [(c, tabla.TITULOS[c], c in columnas) for c in permitidas],
        "filtros": request.GET, "puede": {f: tabla.FILTRO_COLUMNA[f] in permitidas for f in tabla.FILTRO_COLUMNA},
        "municipios": Municipio.objects.order_by("nombre"),
        "tipos_documento": TipoDocumentoAmbiental.objects.order_by("nombre"),
        "categorias": Categoria.objects.order_by("nombre"), "tipos_ingreso": TipoIngreso.objects.order_by("nombre"),
        "tecnicos": vigentes.exclude(tecnico="").values_list("tecnico", flat=True).distinct().order_by("tecnico"),
        "legales": vigentes.exclude(legal="").values_list("legal", flat=True).distinct().order_by("legal"),
        # Fila «Pegar desde Excel» sobre la tabla (11.4): columnas en el orden de la planilla del CD.
        "pegar": {"columnas": {d: [{"campo": c, "titulo": carga.TITULO[c]} for c in cols] for d, cols in carga.FILA_PEGAR.items()},
                  "siguiente": {d: carga.siguiente_numero(d) for d in carga.FILA_PEGAR},
                  "destino": "consultas" if pestana == "consultas" else "tramites",
                  "revisar": reverse("licencias:pegar_revisar"), "guardar": reverse("licencias:pegar_guardar")},
    })


@login_required
def movil(request):
    """Interfaz móvil instalable de Licencias (consulta online inicial)."""
    _solo_licencias(request.user)
    return render(request, "licencias/movil.html")


@login_required
@require_GET
def service_worker(request):
    """Sirve el worker desde /licencias/ para que pueda controlar esa ruta."""
    _solo_licencias(request.user)
    ruta = Path(__file__).resolve().parent / "static" / "licencias" / "sw.js"
    respuesta = FileResponse(ruta.open("rb"), content_type="application/javascript; charset=utf-8")
    respuesta["Service-Worker-Allowed"] = "/licencias/"
    respuesta["Cache-Control"] = "no-cache"
    return respuesta


@require_GET
def manifest(request):
    """El MIME de .webmanifest varía entre instalaciones de Windows; fijarlo aquí."""
    ruta = Path(__file__).resolve().parent / "static" / "licencias" / "manifest.webmanifest"
    respuesta = FileResponse(ruta.open("rb"), content_type="application/manifest+json; charset=utf-8")
    respuesta["Cache-Control"] = "public, max-age=3600"
    return respuesta


@login_required
@require_POST
def columnas(request):
    """Guarda las columnas que el usuario eligió ver (solo entre las que permite su rol)."""
    _solo_licencias(request.user)
    tabla.guardar_columnas(request.user, request.POST.getlist("columnas"))
    volver = request.POST.get("volver", "")
    if not url_has_allowed_host_and_scheme(volver, allowed_hosts={request.get_host()}):
        volver = reverse("licencias:inicio")
    return redirect(volver)


@login_required
def excel(request):
    """Lo filtrado en la tabla, con las mismas columnas visibles (todas las páginas)."""
    usuario = request.user
    _solo_licencias(usuario)
    qs, pestana = tabla.consulta(usuario, request.GET)
    columnas = tabla.columnas_visibles(usuario)
    ctx = tabla.Contexto()
    libro = Workbook()
    hoja = libro.active
    hoja.title = dict(tabla.PESTANAS)[pestana][:31]
    hoja.append([tabla.TITULOS[c] for c in columnas])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
        celda.fill = PatternFill("solid", fgColor="D1E7DD")
    rojo, amarillo = PatternFill("solid", fgColor="F8D7DA"), PatternFill("solid", fgColor="FFF3CD")
    for _, estado, valores in tabla.filas(qs, columnas, ctx):
        hoja.append(valores)
        if estado:
            for celda in hoja[hoja.max_row]:
                celda.fill = rojo if estado == "vencido" else amarillo
    for j, c in enumerate(columnas, start=1):
        hoja.column_dimensions[hoja.cell(row=1, column=j).column_letter].width = 14 if c not in ("aop", "observaciones") else 45
        for fila in hoja.iter_rows(min_row=2, min_col=j, max_col=j):
            if isinstance(fila[0].value, date):
                fila[0].number_format = "DD/MM/YYYY"
    hoja.freeze_panes = "A2"
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="licencias-{pestana}-{date.today():%Y-%m-%d}.xlsx"'
    return respuesta


# ---------------------------------------------------------------- revisor de datos (11.5, §11.6)


def _miles(n):
    return f"{n:,}".replace(",", ".")


@login_required
def revision_datos(request):
    """Lo escrito que no coincide con la configuración, para asignarlo de una vez (Administrador de licencias)."""
    _solo_administrador(request.user)
    seccion = request.GET.get("seccion") or request.POST.get("seccion") or "categoria"
    if seccion not in dict(revision.SECCIONES):
        seccion = "categoria"
    volver = f"{reverse('licencias:revision')}?seccion={seccion}"

    if request.method == "POST":
        accion, clave, usuario = request.POST.get("accion"), request.POST.get("clave", ""), request.user
        try:
            if seccion in revision.LISTAS:
                modelo = revision.LISTAS[seccion][1]
                if accion == "coincidentes":
                    n = revision.asignar_coincidentes(seccion, usuario)
                    messages.success(request, f"{_miles(n)} trámites asignados a valores que ya están en la configuración.")
                elif accion == "agregar":
                    valor, n = revision.agregar_a_lista(seccion, clave, request.POST.get("nombre", ""), usuario)
                    messages.success(request, f"«{valor}» agregado a la configuración; {_miles(n)} trámites corregidos.")
                elif accion == "asignar":
                    valor = modelo.objects.filter(pk=request.POST.get("valor") or 0).first()
                    if valor is None:
                        raise ValidationError("Elija un valor de la lista.")
                    n = revision.asignar_lista(seccion, clave, valor, usuario)
                    messages.success(request, f"«{request.POST.get('muestra', clave)}» → {valor}: {_miles(n)} trámites corregidos.")
            elif seccion == "municipio" and accion == "asignar":
                municipio = revision.municipio_por_id(request.POST.get("valor") or 0)
                if municipio is None:
                    raise ValidationError("Elija un municipio.")
                n = revision.asignar_municipio(clave, municipio, usuario)
                messages.success(request, f"«{request.POST.get('muestra', clave)}» → {municipio}: agregado a {_miles(n)} AOP.")
            elif seccion in revision.TEXTOS and accion == "unificar":
                nuevo = request.POST.get("nombre", "")
                n = revision.unificar_texto(seccion, clave, nuevo, usuario)
                messages.success(request, f"«{request.POST.get('muestra', clave)}» → «{' '.join(nuevo.split())}»: "
                                          f"{_miles(n)} trámites corregidos.")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        return redirect(volver)

    contexto = {"secciones": revision.SECCIONES, "seccion": seccion, "titulo_seccion": dict(revision.SECCIONES)[seccion]}
    if seccion in revision.LISTAS:
        grupos = revision.pendientes_lista(seccion)
        contexto.update(tipo="lista", grupos=grupos, opciones=revision.LISTAS[seccion][1].objects.filter(activo=True),
                        total=sum(g.cantidad for g in grupos), coinciden=sum(g.cantidad for g in grupos if g.coincide))
    elif seccion == "municipio":
        grupos = revision.pendientes_municipio()
        contexto.update(tipo="municipio", grupos=grupos, opciones=Municipio.objects.order_by("nombre"),
                        total=sum(g.cantidad for g in grupos))
    elif seccion in revision.TEXTOS:
        grupos = revision.pendientes_texto(seccion)
        contexto.update(tipo="texto", grupos=grupos, total=sum(g.cantidad for g in grupos),
                        a_revisar=sum(1 for g in grupos if g.sugerencias or len(g.formas) > 1))
    else:
        contexto.update(tipo="controles", controles=revision.controles())
    return render(request, "licencias/revision.html", contexto)


# ---------------------------------------------------------------- configuración (Administrador de licencias)

# clave -> (título, modelo, campos, ayuda)
LISTAS = {
    "categorias": ("Categorías y sus días", Categoria, ["nombre", "dias", "contar_desde", "dias_habiles", "es_final", "activo"],
                   "Lista libre del área. «Días» vacío = sin alerta. El vencimiento se cuenta desde la fecha elegida, "
                   "en días calendario o hábiles (sin fines de semana ni feriados)."),
    "tipos_documento": ("Tipos de documento", TipoDocumentoAmbiental,
                        ["nombre", "sigla", "periodicidad", "es_consulta_categoria", "activo"],
                        "Anual = la AOP debe presentarlo cada gestión (IMA). «Es consulta de categoría» los muestra en esa pestaña."),
    "tipos_ingreso": ("Tipos de ingreso", TipoIngreso, ["nombre", "activo"], ""),
    "feriados": ("Feriados", Feriado, ["fecha", "nombre"], "Solo para las categorías que cuentan días hábiles."),
}
SECCIONES = [(k, v[0]) for k, v in LISTAS.items()] + [
    ("general", "General y columnas"), ("intercambio", "Permisos de intercambio PWA")]


class GeneralForm(forms.ModelForm):
    columnas_funcionario = forms.MultipleChoiceField(
        label="Columnas que ve el funcionario", choices=COLUMNAS, widget=forms.CheckboxSelectMultiple, required=False,
        help_text="El Administrador de licencias ve siempre todas. Al principio son las mismas de la app anterior.")

    class Meta:
        model = ConfiguracionLicencias
        fields = ["dias_aviso", "columnas_funcionario"]


class PerfilIntercambioForm(forms.ModelForm):
    columnas_lectura = forms.MultipleChoiceField(
        label="Columnas que puede recibir y ver", choices=COLUMNAS, required=False,
        widget=forms.CheckboxSelectMultiple)
    columnas_escritura = forms.MultipleChoiceField(
        label="Columnas que puede crear o modificar", choices=[c for c in COLUMNAS if c[0] not in
                                                                {"id", "mes", "anio", "vencimiento", "registrado_por"}],
        required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = PerfilIntercambioLicencias
        fields = ["rol", "sede", "operacion", "columnas_lectura", "columnas_escritura", "activa"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.roles import ADMIN_LICENCIAS, FUNCIONARIO_LICENCIAS

        self.fields["rol"].queryset = Group.objects.filter(name__in=(FUNCIONARIO_LICENCIAS, ADMIN_LICENCIAS)).order_by("name")

    def clean(self):
        datos = super().clean()
        lectura = set(datos.get("columnas_lectura") or [])
        escritura = set(datos.get("columnas_escritura") or [])
        if escritura - lectura:
            self.add_error("columnas_escritura", "Toda columna editable también debe estar autorizada para lectura.")
        return datos


@login_required
def configuracion(request):
    _solo_administrador(request.user)
    seccion = request.GET.get("seccion", "categorias")
    if seccion not in dict(SECCIONES):
        seccion = "categorias"
    datos = request.POST if request.method == "POST" else None
    volver = f"{reverse('licencias:configuracion')}?seccion={seccion}"
    contexto = {"secciones": SECCIONES, "seccion": seccion, "titulo_seccion": dict(SECCIONES)[seccion]}

    if seccion == "general":
        form = GeneralForm(datos, instance=ConfiguracionLicencias.actual())
        if datos is not None and form.is_valid():
            form.save()
            messages.success(request, "Configuración guardada.")
            return redirect(volver)
        contexto["form"] = form
    elif seccion == "intercambio":
        clase = modelformset_factory(PerfilIntercambioLicencias, form=PerfilIntercambioForm, extra=1, can_delete=True)
        formset = clase(datos, queryset=PerfilIntercambioLicencias.objects.all(), prefix="intercambio")
        if datos is not None and formset.is_valid():
            with transaction.atomic():
                formset.save()
            messages.success(request, "Permisos de intercambio guardados. Sin perfil activo, la operación queda denegada.")
            return redirect(volver)
        contexto.update(formset=formset,
                        ayuda="Cada fila autoriza un rol, una sede y una operación. La API entregará solo las columnas "
                              "de lectura y rechazará cambios fuera de las columnas de escritura. No se habilitan "
                              "operaciones automáticamente: cree y active los perfiles que correspondan.")
    else:
        titulo, modelo, campos, ayuda = LISTAS[seccion]
        clase = modelformset_factory(modelo, fields=campos, extra=1, can_delete=True, formfield_callback=_fecha)
        formset = clase(datos, queryset=modelo.objects.all(), prefix=seccion)
        if datos is not None and formset.is_valid():
            try:
                with transaction.atomic():
                    formset.save()
            except ProtectedError:
                messages.error(request, "No se puede borrar un valor que ya usan trámites: desactívelo (columna «Activo»).")
            else:
                messages.success(request, f"{titulo}: cambios guardados.")
                return redirect(volver)
        contexto.update(formset=formset, ayuda=ayuda)
    return render(request, "licencias/configuracion.html", contexto)


# ---------------------------------------------------------------- alertas (11.6, §11.5)

SECCIONES_ALERTA = [("vencidos", "Vencidos"), ("por_vencer", "Por vencer"), ("anuales", "Documento anual no presentado"),
                    ("revisar", "Datos por revisar")]
COLUMNAS_ALERTA = ["id", "numero", "aop", "tipo_documento", "categoria", "tecnico", "fecha_presentacion", "fecha_resultado"]
POR_PAGINA_ALERTA = 100


def _filtrar_plazos(lista, anio, tecnico):
    """Los plazos de la lista que cumplen los filtros, y los años presentes (para elegir)."""
    datos = {t["id"]: t for t in Tramite.objects.filter(id__in=[p.id for p in lista]).values("id", "fecha_presentacion", "tecnico")}
    anios = sorted({d["fecha_presentacion"].year for d in datos.values() if d["fecha_presentacion"]}, reverse=True)
    elegidos = []
    for p in lista:
        d = datos.get(p.id)
        if d is None or (anio and (d["fecha_presentacion"] is None or d["fecha_presentacion"].year != anio)):
            continue
        if tecnico and tecnico.lower() not in d["tecnico"].lower():
            continue
        elegidos.append(p)
    return elegidos, anios


def _tramites_de(plazos):
    tramites = Tramite.objects.select_related("aop", "tipo_documento", "categoria").in_bulk([p.id for p in plazos])
    return [(tramites[p.id], p) for p in plazos if p.id in tramites]


@login_required
def alertas(request):
    """Vencidos, por vencer, documento anual no presentado y datos por revisar (ambos roles)."""
    usuario = request.user
    _solo_licencias(usuario)
    administra = alcance.administra_licencias(usuario)
    secciones = [s for s in SECCIONES_ALERTA if s[0] != "revisar" or administra]
    seccion = request.GET.get("seccion")
    if seccion not in dict(secciones):
        seccion = "vencidos"
    vencidos, por_vencer = calculo.plazos()
    anuales = calculo.anuales_pendientes()
    calculo.guardar_contador(vencidos, por_vencer, anuales)
    permitidas = tabla.columnas_permitidas(usuario)
    columnas = [c for c in COLUMNAS_ALERTA if c in permitidas]
    if request.GET.get("excel"):
        return _excel_alertas(vencidos, por_vencer, anuales, columnas)

    cantidades = {"vencidos": len(vencidos), "por_vencer": len(por_vencer), "anuales": len(anuales)}
    if administra:
        cantidades["revisar"] = calculo.por_revisar()
    contexto = {"secciones": [(c, n, cantidades[c]) for c, n in secciones], "seccion": seccion,
                "titulo_seccion": dict(secciones)[seccion], "filtros": request.GET,
                "configuradas": Categoria.objects.filter(dias__isnull=False).exists(),
                "aviso": ConfiguracionLicencias.actual().dias_aviso, "por_revisar": cantidades.get("revisar")}
    if seccion in ("vencidos", "por_vencer"):
        tecnico = request.GET.get("tecnico", "").strip() if "tecnico" in permitidas else ""
        lista, anios = _filtrar_plazos(vencidos if seccion == "vencidos" else por_vencer,
                                       tabla._entero(request.GET.get("anio")), tecnico)
        pagina = Paginator(lista, POR_PAGINA_ALERTA).get_page(request.GET.get("pagina"))
        ctx = tabla.Contexto()
        contexto.update({
            "pagina": pagina, "total": len(lista), "anios": anios, "puede_tecnico": "tecnico" in permitidas,
            "encabezados": [tabla.TITULOS[c] for c in columnas],
            "filas": [(t, p, [_mostrar(tabla.valor(t, c, ctx)) for c in columnas]) for t, p in _tramites_de(pagina.object_list)],
            "sin_pagina": _parametros_sin(request, "pagina")})
    elif seccion == "anuales":
        contexto["anuales"] = anuales
        contexto["anio"] = date.today().year
    return render(request, "licencias/alertas.html", contexto)


def _excel_alertas(vencidos, por_vencer, anuales, columnas):
    libro = Workbook()
    libro.remove(libro.active)
    ctx = tabla.Contexto()
    negrita, verde = Font(bold=True), PatternFill("solid", fgColor="D1E7DD")

    def hoja_nueva(titulo, encabezados):
        hoja = libro.create_sheet(titulo)
        hoja.append(encabezados)
        for celda in hoja[1]:
            celda.font, celda.fill = negrita, verde
        hoja.freeze_panes = "A2"
        return hoja

    for titulo, lista, dias in (("Vencidos", vencidos, "Días de atraso"), ("Por vencer", por_vencer, "Días que faltan")):
        hoja = hoja_nueva(titulo, [tabla.TITULOS[c] for c in columnas] + ["Vence", dias])
        for t, p in _tramites_de(lista):
            hoja.append([tabla.valor(t, c, ctx) for c in columnas] + [p.vence, p.dias])
    hoja = hoja_nueva("Anual no presentado", ["AOP", "Documento", "Última presentación", "Trámite"])
    for a in anuales:
        hoja.append([a.aop, a.tipo, a.ultima, a.tramite_id])
    for hoja in libro.worksheets:
        for columna in hoja.columns:
            letra = columna[0].column_letter
            hoja.column_dimensions[letra].width = 45 if columna[0].value == "AOP" else 15
            for celda in columna[1:]:
                if isinstance(celda.value, date):
                    celda.number_format = "DD/MM/YYYY"
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="licencias-alertas-{date.today():%Y-%m-%d}.xlsx"'
    return respuesta
