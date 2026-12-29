"""
Seguimiento de carpetas (D44): préstamo y devolución de la carpeta de cada AOP, carpetas fuera de biblioteca,
informe de movimientos y la «Hoja de registro de biblioteca» por AOP (para imprimir o en Excel).

Prestan y reciben el Administrador y el Funcionario de licencias; el Director consulta y saca los informes.
La hoja se llena con lo que ya existe; «Inicio de actividades», «C.R.L.», «Copia legalizada» y «Actualización»
quedan en blanco hasta que se registren como datos.
"""

import io
from dataclasses import dataclass, field
from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side

from core import alcance
from core.texto import normalizar

from .models import AOP, ConfiguracionLicencias, PrestamoCarpeta, Tramite

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOTA_IMPORTACION = "Importado de la planilla de licencias aprobadas."


def _solo_licencias(usuario):
    if not alcance.ve_licencias(usuario):
        raise PermissionDenied


def puede_prestar(usuario):
    return usuario.has_perm("licencias.add_prestamocarpeta")


def _fecha(campo, **kwargs):
    formulario = campo.formfield(**kwargs)
    if isinstance(formulario, forms.DateField):
        formulario.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    return formulario


class PrestamoForm(forms.ModelForm):
    class Meta:
        model = PrestamoCarpeta
        fields = ["fecha_prestamo", "solicitante", "tipo", "motivo", "ci_ce_informe"]
        widgets = {"solicitante": forms.TextInput(attrs={"list": "lista-solicitantes", "autocomplete": "off"})}
        formfield_callback = _fecha

    def clean_fecha_prestamo(self):
        fecha = self.cleaned_data["fecha_prestamo"]
        if fecha > date.today():
            raise forms.ValidationError("La fecha de préstamo no puede ser futura.")
        return fecha

    def clean_solicitante(self):
        return " ".join(self.cleaned_data["solicitante"].split())


def solicitantes():
    """Técnicos y legales que ya figuran en los trámites, y quienes ya pidieron carpetas (para sugerir)."""
    vigentes = Tramite.objects.filter(eliminado=False)
    nombres = set(vigentes.exclude(tecnico="").values_list("tecnico", flat=True).distinct())
    nombres |= set(vigentes.exclude(legal="").values_list("legal", flat=True).distinct())
    nombres |= set(PrestamoCarpeta.objects.values_list("solicitante", flat=True).distinct())
    return sorted(nombres, key=normalizar)


def contexto_ficha(aop, usuario):
    """Lo que la ficha de la AOP muestra de su carpeta."""
    abierto = aop.prestamos.filter(fecha_devolucion__isnull=True).first()
    return {"prestamo_abierto": abierto, "prestamos": aop.prestamos.select_related("registrado_por", "recibido_por")[:10],
            "puede_prestar": puede_prestar(usuario), "dias_prestamo": ConfiguracionLicencias.actual().dias_prestamo,
            "form_prestamo": PrestamoForm(initial={"fecha_prestamo": date.today()}) if not abierto else None,
            "solicitantes": solicitantes() if puede_prestar(usuario) and not abierto else []}


@login_required
@require_POST
def prestar(request, pk):
    if not puede_prestar(request.user):
        raise PermissionDenied
    aop = get_object_or_404(AOP, pk=pk, eliminado=False)
    form = PrestamoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "No se registró el préstamo: " + " ".join(e for errores in form.errors.values() for e in errores))
        return redirect("licencias:aop", aop.pk)
    prestamo = form.save(commit=False)
    prestamo.aop, prestamo.registrado_por = aop, request.user
    prestamo._history_user = request.user
    try:
        with transaction.atomic():
            prestamo.save()
    except IntegrityError:
        messages.error(request, "La carpeta ya está prestada: registre primero su devolución.")
    else:
        messages.success(request, f"Carpeta prestada a {prestamo.solicitante}.")
    return redirect("licencias:aop", aop.pk)


@login_required
@require_POST
def devolver(request, pk):
    if not puede_prestar(request.user):
        raise PermissionDenied
    prestamo = get_object_or_404(PrestamoCarpeta, pk=pk, fecha_devolucion__isnull=True)
    try:
        fecha = date.fromisoformat(request.POST.get("fecha_devolucion") or date.today().isoformat())
    except ValueError:
        fecha = None
    if fecha is None or fecha < prestamo.fecha_prestamo or fecha > date.today():
        messages.error(request, "Fecha de devolución no válida (entre el préstamo y hoy).")
        return redirect("licencias:aop", prestamo.aop_id)
    prestamo.fecha_devolucion, prestamo.recibido_por = fecha, request.user
    prestamo._history_user = request.user
    prestamo.save()
    messages.success(request, "Devolución registrada: la carpeta volvió a la biblioteca.")
    if request.POST.get("volver") == "carpetas":
        return redirect("licencias:carpetas")
    return redirect("licencias:aop", prestamo.aop_id)


# ---------------------------------------------------------------- carpetas fuera y movimientos

def _movimientos(g):
    qs = PrestamoCarpeta.objects.select_related("aop", "registrado_por", "recibido_por")
    desde, hasta = _fecha_param(g.get("desde")), _fecha_param(g.get("hasta"))
    if desde:
        qs = qs.filter(Q(fecha_prestamo__gte=desde) | Q(fecha_devolucion__gte=desde))
    if hasta:
        qs = qs.filter(fecha_prestamo__lte=hasta)
    if g.get("persona", "").strip():
        qs = qs.filter(solicitante__icontains=g["persona"].strip())
    for palabra in normalizar(g.get("aop", "")).split():
        qs = qs.filter(aop__clave__contains=palabra)
    if g.get("estado") == "fuera":
        qs = qs.filter(fecha_devolucion__isnull=True)
    elif g.get("estado") == "devueltas":
        qs = qs.filter(fecha_devolucion__isnull=False)
    return qs.order_by("-fecha_prestamo", "-id")


def _fecha_param(valor):
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


@login_required
def carpetas(request):
    """Carpetas fuera de biblioteca (quién la tiene y desde hace cuántos días) y el informe de movimientos."""
    _solo_licencias(request.user)
    hoy, limite = date.today(), ConfiguracionLicencias.actual().dias_prestamo
    g = request.GET
    if g.get("excel"):
        return _excel_movimientos(_movimientos(g), hoy)
    fuera = [(p, p.dias_fuera(hoy)) for p in PrestamoCarpeta.objects.filter(fecha_devolucion__isnull=True)
             .select_related("aop", "registrado_por").order_by("fecha_prestamo", "id")]
    vista = g.get("vista", "fuera")
    contexto = {"fuera": fuera, "limite": limite, "atrasadas": sum(d > limite for _, d in fuera), "vista": vista,
                "filtros": g, "puede_prestar": puede_prestar(request.user), "hoy": hoy}
    if vista == "movimientos":
        movimientos = list(_movimientos(g)[:500])
        contexto["movimientos"] = [(p, p.dias_fuera(hoy)) for p in movimientos]
        contexto["parametros"] = g.urlencode()
    return render(request, "licencias/carpetas.html", contexto)


def _excel_movimientos(qs, hoy):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Movimientos"
    hoja.append(["Fecha de préstamo", "AOP", "Solicitante", "Técnico/Legal", "Motivo", "CI/CE (informe)", "Fecha de devolución",
                 "Días fuera", "Registró", "Recibió"])
    for c in hoja[1]:
        c.font = Font(bold=True)
    for p in qs:
        hoja.append([p.fecha_prestamo, p.aop.nombre, p.solicitante, p.get_tipo_display(), p.motivo, p.ci_ce_informe,
                     p.fecha_devolucion, p.dias_fuera(hoy), str(p.registrado_por), str(p.recibido_por or "")])
    for fila in hoja.iter_rows(min_row=2):
        for c in (fila[0], fila[6]):
            c.number_format = "DD/MM/YYYY"
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = 'attachment; filename="movimientos_carpetas.xlsx"'
    return respuesta


# ---------------------------------------------------------------- Hoja de registro de biblioteca

def _es_ima(t):
    return bool(t.tipo_documento_id and (t.tipo_documento.sigla or "").upper() == "IMA")


APR, OBS = "APR", "OBS"   # aprobado / observado


def _resultado(t):
    """APR (categoría final), OBS (categoría «OBS…») o None (en trámite u otro resultado: no va a la hoja)."""
    if not t.categoria_id:
        return None
    if normalizar(t.categoria.nombre).startswith("obs"):
        return OBS
    return APR if t.categoria.es_final else None


def _gestion(t):
    fecha = t.fecha_presentacion or t.fecha_resultado
    return fecha.year if fecha else None


@dataclass
class Hoja:
    aop: AOP
    licencia: Tramite | None
    observaciones: list = field(default_factory=list)
    imas: list = field(default_factory=list)              # [(gestión, resultado, trámite)]
    renovaciones: list = field(default_factory=list)      # [trámite]
    imas_renovacion: list = field(default_factory=list)   # [(gestión, resultado, trámite)]
    prestamos: list = field(default_factory=list)


def hoja_de(aop):
    tramites = list(aop.tramites.filter(eliminado=False)
                    .select_related("categoria", "tipo_documento", "tipo_ingreso")
                    .order_by("fecha_presentacion", "id"))
    con_licencia = [t for t in tramites if t.codigo_licencia or (t.categoria_id and t.categoria.es_final and not _es_ima(t))]
    licencia = max(con_licencia, key=lambda t: (t.fecha_resultado or t.fecha_presentacion or date.min, t.pk), default=None)
    observaciones = []
    for t in tramites:
        texto = " ".join(t.observaciones.replace(NOTA_IMPORTACION, "").split())
        if texto and texto not in observaciones:
            observaciones.append(texto)
    renovaciones = [t for t in tramites if t.tipo_ingreso_id and normalizar(t.tipo_ingreso.nombre).startswith("renovacion")]
    desde = min((t.fecha_presentacion for t in renovaciones if t.fecha_presentacion), default=None)
    imas, imas_renovacion = [], []
    for t in tramites:
        if not _es_ima(t):
            continue
        fila = (_gestion(t), _resultado(t), t)
        (imas_renovacion if desde and t.fecha_presentacion and t.fecha_presentacion >= desde else imas).append(fila)
    return Hoja(aop=aop, licencia=licencia, observaciones=observaciones, imas=imas, renovaciones=renovaciones,
                imas_renovacion=imas_renovacion,
                prestamos=list(aop.prestamos.select_related("registrado_por", "recibido_por").order_by("fecha_prestamo", "id")))


def fechas_imas(filas):
    """{"APR": "dd/mm/aaaa; …", "OBS": "…"}: en la hoja solo van las fechas en que se aprobó u observó cada IMA
    (la del resultado; si no la tiene, la de presentación)."""
    fechas = {APR: [], OBS: []}
    for _, resultado, t in filas:
        fecha = t.fecha_resultado or t.fecha_presentacion
        if resultado in fechas and fecha:
            fechas[resultado].append(fecha)
    return {r: "; ".join(f"{f:%d/%m/%Y}" for f in sorted(lista)) for r, lista in fechas.items()}


@login_required
def hoja_biblioteca(request, pk):
    _solo_licencias(request.user)
    aop = get_object_or_404(AOP.objects.select_related("representante"), pk=pk, eliminado=False)
    hoja = hoja_de(aop)
    if request.GET.get("excel"):
        return _excel_hoja(hoja)
    vacias = max(0, 12 - len(hoja.prestamos))
    return render(request, "licencias/hoja_biblioteca.html", {"hoja": hoja, "vacias": range(vacias),
                                                               "imas": fechas_imas(hoja.imas),
                                                               "imas_renovacion": fechas_imas(hoja.imas_renovacion)})


def _excel_hoja(hoja):
    libro = Workbook()
    ws = libro.active
    ws.title = "Hoja de registro"
    fina = Side(style="thin")
    borde = Border(left=fina, right=fina, top=fina, bottom=fina)
    ws.merge_cells("A1:G1")
    ws["A1"] = "HOJA DE REGISTRO DE BIBLIOTECA"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(horizontal="center")
    lic = hoja.licencia
    cabecera = [
        ("AOP", hoja.aop.nombre),
        ("Licencia", " · ".join(x for x in [lic.categoria.nombre if lic and lic.categoria_id else "",
                                              lic.codigo_licencia if lic else "",
                                              lic.fecha_resultado.strftime("%d/%m/%Y") if lic and lic.fecha_resultado else ""] if x)),
        ("Inicio de actividades", ""), ("C.R.L.", ""), ("Copia legalizada", ""), ("Actualización", ""),
        ("IMAs APR (aprobado)", fechas_imas(hoja.imas)[APR]),
        ("IMAs OBS (observado)", fechas_imas(hoja.imas)[OBS]),
        ("Renovación", "; ".join(f"{t.fecha_presentacion:%d/%m/%Y}" if t.fecha_presentacion else f"#{t.pk}"
                                 for t in hoja.renovaciones)),
        ("IMAs renovación APR", fechas_imas(hoja.imas_renovacion)[APR]),
        ("IMAs renovación OBS", fechas_imas(hoja.imas_renovacion)[OBS]),
        ("Observaciones", "\n".join(hoja.observaciones)),
    ]
    fila = 3
    for titulo, valor in cabecera:
        ws.cell(fila, 1, titulo).font = Font(bold=True)
        ws.merge_cells(start_row=fila, start_column=2, end_row=fila, end_column=7)
        ws.cell(fila, 2, valor).alignment = Alignment(wrap_text=True, vertical="top")
        for col in range(1, 8):
            ws.cell(fila, col).border = borde
        fila += 1
    fila += 1
    ws.cell(fila, 1, "REGISTRO DEL PERSONAL QUE SOLICITÓ").font = Font(bold=True)
    fila += 1
    for col, titulo in enumerate(["Fecha", "Técnico/Legal", "Motivo", "CI/CE (informe)", "Devolución", "Recibió", "Firma"], 1):
        c = ws.cell(fila, col, titulo)
        c.font, c.border = Font(bold=True), borde
    for p in hoja.prestamos:
        fila += 1
        valores = [p.fecha_prestamo, f"{p.solicitante} ({p.get_tipo_display()})", p.motivo, p.ci_ce_informe,
                   p.fecha_devolucion, str(p.recibido_por or ""), ""]
        for col, v in enumerate(valores, 1):
            c = ws.cell(fila, col, v)
            c.border = borde
            if isinstance(v, date):
                c.number_format = "DD/MM/YYYY"
    for col, ancho in zip("ABCDEFG", [22, 30, 34, 18, 14, 18, 18]):
        ws.column_dimensions[col].width = ancho
    salida = io.BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(), content_type=XLSX)
    respuesta["Content-Disposition"] = f'attachment; filename="hoja_biblioteca_aop_{hoja.aop.pk}.xlsx"'
    return respuesta
