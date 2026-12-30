"""
Formularios de licencias (etapa 11.3): agregar y editar trámites, ficha de la AOP y papelera.

- La AOP se escribe: si coincide con una existente se usa esa (un reingreso no la duplica);
  si es nueva y se parece a otras, se avisa y hay que confirmar antes de crearla.
- Representante y consultor se escriben por nombre: se usa la persona existente o se crea.
- El funcionario solo ve (y por lo tanto solo cambia) las columnas que le habilitó el administrador.
- Enviar a la papelera y restaurar: el Administrador de licencias (permiso de borrar).
"""

from django import forms
from django.conf import settings
from django.contrib.gis.geos import Point
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core import alcance
from core import coordenadas
from core.models import Persona
from core.texto import normalizar, similitud
from proyectos.models import Proyecto
from territorio.models import Municipio

from . import carga, carpetas, tabla
from .models import AOP, Categoria, Sector, TipoDocumentoAmbiental, TipoIngreso, Tramite

# Campo del formulario -> columna de la tabla que lo habilita (si el rol no ve la columna, no ve el campo).
CAMPOS_TRAMITE = [
    ("numero", "numero"), ("numero_asignado", "numero_asignado"), ("fecha_presentacion", "fecha_presentacion"),
    ("tipo_documento", "tipo_documento"), ("gestion_documento", "gestion_documento"), ("tipo_ingreso", "tipo_ingreso"),
    ("tecnico", "tecnico"), ("legal", "legal"), ("categoria", "categoria"), ("fecha_resultado", "fecha_resultado"),
    ("codigo_licencia", "codigo_licencia"),
    ("entregado", "entregado"), ("fecha_recepcion", "fecha_recepcion"), ("nro_recepcion", "nro_recepcion"),
    ("observaciones", "observaciones"),
]
CAMPOS_AOP = [("municipios", "municipios"), ("representante", "representante"), ("consultor", "consultor"),
              ("telefono", "telefono"), ("correo", "correo")]
PARECIDO = 0.82


def _fecha(campo, **kwargs):
    formulario = campo.formfield(**kwargs)
    if isinstance(formulario, forms.DateField):
        formulario.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    return formulario


def aops_parecidas(nombre, excluir=None, limite=6):
    """AOP vigentes cuyo nombre se parece (para avisar antes de crear una duplicada)."""
    clave = normalizar(nombre)
    if not clave:
        return []
    candidatas = AOP.objects.filter(eliminado=False)
    if excluir:
        candidatas = candidatas.exclude(pk=excluir)
    puntajes = [(similitud(clave, a.clave), a) for a in candidatas.only("id", "nombre", "clave")]
    return [a for p, a in sorted(puntajes, key=lambda x: -x[0]) if p >= PARECIDO][:limite]


def _persona(nombre):
    """La persona con ese nombre (sin distinguir mayúsculas) o una nueva. Vacío = ninguna."""
    nombre = " ".join((nombre or "").split())
    if not nombre:
        return None
    return Persona.objects.filter(nombre__iexact=nombre).order_by("id").first() or Persona.objects.create(nombre=nombre)


class DatosAOP(forms.Form):
    """Campos de la AOP: se usan en el trámite y en la ficha de la AOP."""

    municipios = forms.ModelMultipleChoiceField(queryset=Municipio.objects.order_by("nombre"), required=False,
                                                widget=forms.CheckboxSelectMultiple,
                                                help_text="Una AOP puede abarcar varios municipios.")
    representante = forms.CharField(label="Representante legal", max_length=150, required=False,
                                    widget=forms.TextInput(attrs={"list": "lista-personas", "autocomplete": "off"}))
    consultor = forms.CharField(max_length=150, required=False,
                                widget=forms.TextInput(attrs={"list": "lista-personas", "autocomplete": "off"}))
    telefono = forms.CharField(label="Teléfono (consultor o representante)", max_length=40, required=False)
    correo = forms.EmailField(label="Correo del representante", required=False)

    def quitar_campos_no_visibles(self, permitidas):
        for campo, columna in CAMPOS_AOP:
            if columna not in permitidas:
                self.fields.pop(campo, None)

    @staticmethod
    def iniciales(aop):
        if aop is None:
            return {}
        persona = aop.consultor or aop.representante
        return {"municipios": list(aop.municipios.all()), "representante": aop.representante.nombre if aop.representante else "",
                "consultor": aop.consultor.nombre if aop.consultor else "", "telefono": persona.telefono if persona else "",
                "correo": aop.representante.correo if aop.representante else ""}

    def guardar_en(self, aop):
        """Pasa a la AOP lo que el usuario pudo ver y cambiar."""
        d = self.cleaned_data
        if "representante" in self.fields:
            aop.representante = _persona(d.get("representante"))
        if "consultor" in self.fields:
            aop.consultor = _persona(d.get("consultor"))
        # El teléfono es del consultor (o del representante si no hay consultor), como en la tabla.
        persona = aop.consultor or aop.representante
        if "telefono" in self.fields and persona and persona.telefono != d.get("telefono", ""):
            persona.telefono = d.get("telefono", "")
            persona.save()
        if "correo" in self.fields and aop.representante and aop.representante.correo != d.get("correo", ""):
            aop.representante.correo = d.get("correo", "")
            aop.representante.save()
        aop.save()
        if "municipios" in self.fields:
            aop.municipios.set(d.get("municipios") or [])


class TramiteForm(DatosAOP, forms.ModelForm):
    aop_nombre = forms.CharField(label="AOP (actividad, obra o proyecto)", max_length=300,
                                 widget=forms.TextInput(attrs={"autocomplete": "off", "class": "buscar-aop"}),
                                 help_text="Escriba y elija de la lista si ya existe (reingreso); si no existe se crea.")
    aop_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    crear_aop = forms.BooleanField(label="Sí, es una AOP distinta: crearla", required=False)
    proyecto_texto = forms.CharField(label="Proyecto vinculado", required=False,
                                     widget=forms.TextInput(attrs={"autocomplete": "off", "class": "buscar-proyecto",
                                                                   "placeholder": "Código o nombre del proyecto"}),
                                     help_text="Opcional: un proyecto puede tener muchos trámites.")
    proyecto_id = forms.IntegerField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Tramite
        fields = [c for c, _ in CAMPOS_TRAMITE]
        widgets = {"observaciones": forms.Textarea(attrs={"rows": 3}),
                   "tecnico": forms.TextInput(attrs={"list": "lista-tecnicos", "autocomplete": "off"}),
                   "legal": forms.TextInput(attrs={"list": "lista-legales", "autocomplete": "off"})}
        formfield_callback = _fecha

    def __init__(self, *args, usuario, aop_inicial=None, **kwargs):
        instancia = kwargs.get("instance")
        aop = instancia.aop if instancia and instancia.pk else aop_inicial
        iniciales = {**self.iniciales(aop), **kwargs.pop("initial", {})}
        if aop:
            iniciales.update(aop_nombre=aop.nombre, aop_id=aop.pk)
        if instancia and instancia.proyecto_id:
            iniciales.update(proyecto_texto=f"{instancia.proyecto.codigo} – {instancia.proyecto.nombre}",
                             proyecto_id=instancia.proyecto_id)
        super().__init__(*args, initial=iniciales, **kwargs)
        self.parecidas = []
        permitidas = set(tabla.columnas_permitidas(usuario))
        for campo, columna in CAMPOS_TRAMITE:
            if columna not in permitidas:
                self.fields.pop(campo, None)
        if "proyecto" not in permitidas:
            self.fields.pop("proyecto_texto")
            self.fields.pop("proyecto_id")
        self.quitar_campos_no_visibles(permitidas)
        # Solo los valores activos, más el que ya tenga el trámite (para no perderlo al guardar).
        for campo, modelo in (("tipo_documento", TipoDocumentoAmbiental), ("tipo_ingreso", TipoIngreso),
                              ("categoria", Categoria)):
            if campo in self.fields:
                actual = getattr(instancia, f"{campo}_id", None) if instancia else None
                filtro = Q(activo=True) | Q(pk=actual)
                self.fields[campo].queryset = modelo.objects.filter(filtro).order_by("nombre")
                if campo == "tipo_documento":
                    self.fields[campo].label_from_instance = lambda t: f"{t.sigla} – {t.nombre}" if t.sigla else t.nombre

    GRUPOS = [
        ("AOP", ["aop_nombre", "municipios", "representante", "consultor", "telefono", "correo"]),
        ("Trámite", [c for c, _ in CAMPOS_TRAMITE]),
        ("Vínculo con proyectos", ["proyecto_texto"]),
    ]

    def grupos(self):
        """(título, [campos visibles]) en el orden de la página; los grupos vacíos no se muestran."""
        return [(titulo, [self[n] for n in nombres if n in self.fields]) for titulo, nombres in self.GRUPOS
                if any(n in self.fields for n in nombres)]

    def clean(self):
        datos = super().clean()
        nombre =" ".join((datos.get("aop_nombre") or "").split())
        aop = None
        if datos.get("aop_id"):
            aop = AOP.objects.filter(pk=datos["aop_id"], eliminado=False).first()
            if aop and normalizar(aop.nombre) != normalizar(nombre):
                aop = None  # cambió el texto después de elegir: se trata como lo escrito
        if aop is None and nombre:
            aop = AOP.objects.filter(clave=normalizar(nombre), eliminado=False).first()
        if aop is None and nombre and not datos.get("crear_aop"):
            self.parecidas = aops_parecidas(nombre)
            if self.parecidas:
                self.add_error("aop_nombre", "Hay AOP con nombres parecidos: elija una de la lista o marque «es una AOP distinta».")
        self.aop = aop
        self.aop_nueva = nombre if aop is None else None

        if "proyecto_id" in self.fields:
            texto = (datos.get("proyecto_texto") or "").strip()
            self.proyecto = None
            if texto:
                if datos.get("proyecto_id"):
                    self.proyecto = Proyecto.objects.vigentes().filter(pk=datos["proyecto_id"]).first()
                if self.proyecto is None:
                    codigo = texto.split("–")[0].strip()
                    self.proyecto = Proyecto.objects.vigentes().filter(codigo__iexact=codigo).first()
                if self.proyecto is None:
                    self.add_error("proyecto_texto", "No se encontró ese proyecto: elíjalo de la lista o deje el campo vacío.")
        return datos

    def save(self, usuario):
        tramite = super().save(commit=False)
        if self.aop is None:
            self.aop = AOP(nombre=self.aop_nueva)
        self.guardar_en(self.aop)
        tramite.aop = self.aop
        if "proyecto_id" in self.fields:
            tramite.proyecto = self.proyecto
        if not tramite.pk:
            tramite.registrado_por = usuario
        tramite._history_user = usuario
        tramite.save()
        return tramite


class AOPForm(DatosAOP, forms.ModelForm):
    class Meta:
        model = AOP
        fields = ["nombre"]

    def __init__(self, *args, usuario, **kwargs):
        instancia = kwargs.get("instance")
        super().__init__(*args, initial=self.iniciales(instancia), **kwargs)
        self.quitar_campos_no_visibles(set(tabla.columnas_permitidas(usuario)))

    def grupos(self):
        return [("Datos de la AOP", [self[n] for n in ("nombre", "municipios", "representante", "consultor", "telefono", "correo")
                                     if n in self.fields])]

    def clean_nombre(self):
        nombre = " ".join(self.cleaned_data["nombre"].split())
        otra = AOP.objects.filter(clave=normalizar(nombre), eliminado=False).exclude(pk=self.instance.pk).first()
        if otra:
            raise forms.ValidationError(f"Ya existe la AOP «{otra.nombre}».")
        return nombre


class UbicacionForm(forms.Form):
    """Sector y punto de la AOP (D43, D47). La coordenada se escribe en cualquiera de los tres formatos que llegan
    (UTM zona 19S/20S, grados decimales o grados-minutos-segundos) o con un clic en el mapa; se guarda en WGS84."""

    SISTEMAS = [("utm", "UTM (este, norte)"), ("decimal", "Grados decimales"), ("gms", "Grados, minutos y segundos")]
    ZONAS = [("auto", "Zona automática (según el municipio)"), ("19", "Zona 19 S"), ("20", "Zona 20 S")]

    sector = forms.ModelChoiceField(Sector.objects.filter(activo=True), required=False, empty_label="—")
    sistema = forms.ChoiceField(label="Formato de la coordenada", choices=SISTEMAS, initial="utm", widget=forms.RadioSelect)
    zona = forms.ChoiceField(label="Zona UTM", choices=ZONAS, initial="auto", required=False)
    este = forms.CharField(label="Este (m)", required=False, max_length=40,
                           widget=forms.TextInput(attrs={"placeholder": "797964,20", "inputmode": "decimal"}))
    norte = forms.CharField(label="Norte (m)", required=False, max_length=40,
                            widget=forms.TextInput(attrs={"placeholder": "8075302,54", "inputmode": "decimal"}))
    lat_dec = forms.CharField(label="Latitud", required=False, max_length=40,
                              widget=forms.TextInput(attrs={"placeholder": "-17.405864", "inputmode": "decimal"}))
    lon_dec = forms.CharField(label="Longitud", required=False, max_length=40,
                              widget=forms.TextInput(attrs={"placeholder": "-66.179261", "inputmode": "decimal"}))
    lat_gms = forms.CharField(label="Latitud", required=False, max_length=40,
                              widget=forms.TextInput(attrs={"placeholder": "17°24'21.1\" S"}))
    lon_gms = forms.CharField(label="Longitud", required=False, max_length=40,
                              widget=forms.TextInput(attrs={"placeholder": "66°10'45.3\" O"}))
    quitar = forms.BooleanField(label="Quitar la ubicación", required=False)

    def __init__(self, *args, aop, **kwargs):
        super().__init__(*args, initial={"sector": aop.sector_id}, **kwargs)
        self.aop = aop
        self.avisos = []

    def _punto(self, datos):
        """Punto WGS84 de lo escrito, o None si no se escribió coordenada (se conserva la actual)."""
        from core import coordenadas as c

        from .aprobadas import Territorio, ubicar
        sistema = datos.get("sistema") or "utm"
        if sistema == "utm":
            if not (datos.get("este") or datos.get("norte")):
                return None
            if datos.get("zona") in ("19", "20"):
                return c.desde_utm(datos["este"], datos["norte"], datos["zona"])
            punto, avisos = ubicar(datos.get("este"), datos.get("norte"), self.aop.municipios.first(), Territorio())
            if punto is None:
                raise c.CoordenadaInvalida("; ".join(m for _, m in avisos) or "Coordenada no válida.")
            self.avisos += [m for _, m in avisos]
            return punto
        lat, lon = (datos.get("lat_dec"), datos.get("lon_dec")) if sistema == "decimal" else (datos.get("lat_gms"), datos.get("lon_gms"))
        if not (lat or lon):
            return None
        convertir = c.decimal if sistema == "decimal" else c.gms
        return Point(convertir(lon, "lon"), convertir(lat, "lat"), srid=4326)

    def clean(self):
        from core.coordenadas import CoordenadaInvalida

        from .aprobadas import Territorio
        datos = super().clean()
        datos["punto"] = self.aop.ubicacion
        if datos.get("quitar"):
            datos["punto"] = None
            return datos
        try:
            punto = self._punto(datos)
        except CoordenadaInvalida as e:
            raise forms.ValidationError(str(e))
        if punto is not None:
            territorio = Territorio()
            cae = territorio.donde(punto)
            if cae is None:
                raise forms.ValidationError("El punto está fuera del departamento. Revise la coordenada (y la zona UTM).")
            municipios = list(self.aop.municipios.all())
            if municipios and cae not in municipios and not self.avisos:
                self.avisos.append(f"El punto cae en {cae.nombre}, no en {', '.join(m.nombre for m in municipios)}.")
            datos["punto"] = punto
        return datos

    def guardar(self, usuario):
        aop = self.aop
        aop.sector = self.cleaned_data.get("sector")
        aop.ubicacion = self.cleaned_data["punto"]
        aop._history_user = usuario
        aop._change_reason = "Ubicación y sector"
        aop.save()


# ---------------------------------------------------------------- utilidades de las vistas


def _solo_licencias(usuario):
    if not alcance.ve_licencias(usuario):
        raise PermissionDenied


def _tramite_visible(usuario, pk):
    tramite = get_object_or_404(Tramite.objects.select_related("aop", "proyecto", "registrado_por"), pk=pk)
    if tramite.eliminado and not alcance.administra_licencias(usuario):
        raise Http404
    return tramite


def _anio_de_numeracion(t):
    """El N.º de folder vuelve a 1 cada año y cada pestaña lleva el suyo: año de ingreso de la planilla o de la fecha."""
    anio = (t.texto_original or {}).get("anio")
    if anio and str(anio).isdigit():
        return int(anio)
    return t.fecha_presentacion.year if t.fecha_presentacion else (t.creado_en.year if t.creado_en else None)


def numeros_repetidos(tramite):
    """Otros trámites con el mismo número en la misma pestaña y el mismo año."""
    if not tramite.numero:
        return []
    consulta = bool(tramite.tipo_documento_id and tramite.tipo_documento.es_consulta_categoria)
    qs = (Tramite.objects.filter(numero__iexact=tramite.numero, eliminado=False).exclude(pk=tramite.pk)
          .filter(tipo_documento__es_consulta_categoria=True) if consulta else
          Tramite.objects.filter(numero__iexact=tramite.numero, eliminado=False).exclude(pk=tramite.pk)
          .exclude(tipo_documento__es_consulta_categoria=True))
    anio = _anio_de_numeracion(tramite)
    return [t for t in qs.select_related("aop").order_by("-id") if _anio_de_numeracion(t) == anio]


def historial(qs, limite=100):
    """Cambios de un registro con historial (más reciente primero), con lo que cambió en cada edición."""
    filas = []
    for r in qs.select_related("history_user").order_by("-history_date")[:limite]:
        cambios = ""
        if r.history_type == "~" and r.prev_record is not None:
            try:
                delta = r.diff_against(r.prev_record, excluded_fields=["actualizado_en", "clave"])
                cambios = "; ".join(f"{c.field}: {c.old if c.old not in (None, '') else '—'} → "
                                    f"{c.new if c.new not in (None, '') else '—'}" for c in delta.changes)
            except Exception:
                cambios = ""
            if not cambios:
                continue
        if r.history_change_reason:
            cambios = f"{r.history_change_reason}. {cambios}".strip(". ") if cambios else r.history_change_reason
        filas.append({"fecha": r.history_date, "usuario": r.history_user,
                      "accion": {"+": "Creado", "~": "Modificado", "-": "Eliminado"}[r.history_type], "cambios": cambios})
    return filas


def _sugerencias():
    vigentes = Tramite.objects.filter(eliminado=False)
    return {"tecnicos": vigentes.exclude(tecnico="").values_list("tecnico", flat=True).distinct().order_by("tecnico"),
            "legales": vigentes.exclude(legal="").values_list("legal", flat=True).distinct().order_by("legal"),
            }  # las personas (miles) se sugieren mientras se escribe: /licencias/buscar/?que=persona


def _avisar_repetidos(request, tramite):
    otros = list(numeros_repetidos(tramite)[:5])
    if otros:
        messages.warning(request, f"El número {tramite.numero} también lo tienen: "
                                  + "; ".join(f"#{t.pk} {t.aop}" for t in otros) + ". Revise si es correcto.")


# ---------------------------------------------------------------- vistas


@login_required
def nuevo(request):
    usuario = request.user
    _solo_licencias(usuario)
    if not usuario.has_perm("licencias.add_tramite"):
        raise PermissionDenied
    aop_inicial = AOP.objects.filter(pk=request.GET.get("aop") or 0, eliminado=False).first()
    form = TramiteForm(request.POST or None, usuario=usuario, aop_inicial=aop_inicial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            tramite = form.save(usuario)
        messages.success(request, f"Trámite #{tramite.pk} registrado para «{tramite.aop}».")
        _avisar_repetidos(request, tramite)
        if "otro" in request.POST:
            return redirect(f"{reverse('licencias:nuevo')}?aop={tramite.aop_id}")
        return redirect("licencias:tramite", tramite.pk)
    return render(request, "licencias/tramite.html", {"form": form, "tramite": None, "puede_editar": True,
                                                      **_sugerencias()})


@login_required
def tramite(request, pk):
    usuario = request.user
    _solo_licencias(usuario)
    t = _tramite_visible(usuario, pk)
    puede_editar = usuario.has_perm("licencias.change_tramite") and not t.eliminado
    form = TramiteForm(request.POST if request.method == "POST" and puede_editar else None, instance=t, usuario=usuario)
    if request.method == "POST" and puede_editar and form.is_valid():
        with transaction.atomic():
            form.save(usuario)
        messages.success(request, "Cambios guardados.")
        _avisar_repetidos(request, t)
        return redirect("licencias:tramite", t.pk)
    ctx = tabla.Contexto()
    ctx.marcar_superados([t])
    estado = ctx.estado_vencimiento(t)
    return render(request, "licencias/tramite.html", {
        "form": form, "tramite": t, "puede_editar": puede_editar,
        "puede_papelera": usuario.has_perm("licencias.delete_tramite"),
        "vence": estado[0], "estado_vence": estado[1], "repetidos": numeros_repetidos(t),
        "texto_original": [(carga.TITULO.get(k, k), v) for k, v in (t.texto_original or {}).items()], "historial": historial(t.history.all()), **_sugerencias()})


@login_required
@require_POST
def papelera(request, pk, accion):
    """accion = «eliminar» (borrado lógico) o «restaurar». Solo con permiso de borrar trámites."""
    if not (alcance.ve_licencias(request.user) and request.user.has_perm("licencias.delete_tramite")):
        raise PermissionDenied
    if accion not in ("eliminar", "restaurar"):
        raise Http404
    t = get_object_or_404(Tramite, pk=pk)
    motivo = " ".join(request.POST.get("motivo", "").split())[:100]
    if not motivo:
        messages.error(request, "Escriba el motivo: queda en el historial del trámite.")
        return redirect("licencias:tramite", t.pk)
    t.eliminado = accion == "eliminar"
    t._history_user = request.user
    t._change_reason = f"{'A la papelera' if t.eliminado else 'Restaurado'}: {motivo}"
    t.save()
    if t.eliminado:
        messages.success(request, f"Trámite #{t.pk} enviado a la papelera. Se puede restaurar desde la pestaña Papelera.")
        return redirect(f"{reverse('licencias:inicio')}")
    messages.success(request, f"Trámite #{t.pk} restaurado.")
    return redirect("licencias:tramite", t.pk)


@login_required
def ficha_aop(request, pk):
    usuario = request.user
    _solo_licencias(usuario)
    aop = get_object_or_404(AOP.objects.select_related("representante", "consultor", "sector"), pk=pk, eliminado=False)
    puede_editar = usuario.has_perm("licencias.change_aop")
    es_ubicacion = request.method == "POST" and request.POST.get("accion") == "ubicacion" and puede_editar
    ubicacion = UbicacionForm(request.POST if es_ubicacion else None, aop=aop)
    if es_ubicacion:
        if ubicacion.is_valid():
            ubicacion.guardar(usuario)
            for aviso in ubicacion.avisos:
                messages.warning(request, aviso)
            messages.success(request, "Ubicación y sector guardados.")
            return redirect("licencias:aop", aop.pk)
    form = AOPForm(request.POST if request.method == "POST" and puede_editar and not es_ubicacion else None, instance=aop, usuario=usuario)
    if request.method == "POST" and puede_editar and form.is_valid():
        form.guardar_en(form.save(commit=False))
        messages.success(request, "Datos de la AOP guardados (valen para todos sus trámites).")
        return redirect("licencias:aop", aop.pk)
    columnas = [c for c in tabla.columnas_visibles(usuario) if c not in ("aop", "municipios", "representante", "consultor", "telefono")]
    ctx = tabla.Contexto()
    tramites = (aop.tramites.filter(eliminado=False).select_related("tipo_documento", "tipo_ingreso", "categoria", "proyecto",
                                                                   "registrado_por", "aop__representante", "aop__consultor")
                .prefetch_related("aop__municipios").order_by("-fecha_presentacion", "-id"))
    return render(request, "licencias/aop.html", {
        "aop": aop, "form": form, "puede_editar": puede_editar, "ubicacion": ubicacion,
        "coordenadas": coordenadas.formatos(aop.ubicacion),
        "mapas_base": settings.MAPAS_BASE, **carpetas.contexto_ficha(aop, usuario), "parecidas": aops_parecidas(aop.nombre, excluir=aop.pk),
        "encabezados": [tabla.TITULOS[c] for c in columnas],
        "filas": [(t, estado, valores) for t, estado, valores in tabla.filas(tramites, columnas, ctx)],
        "historial": historial(aop.history.all()), **_sugerencias()})


@login_required
def buscar(request):
    """Sugerencias para los campos de búsqueda: ?que=aop|proyecto|persona&q=texto."""
    _solo_licencias(request.user)
    q = (request.GET.get("q") or "").strip()
    que = request.GET.get("que")
    if len(q) < 2:
        return JsonResponse({"resultados": []})
    if que == "aop":
        palabras = normalizar(q).split()
        qs = AOP.objects.filter(eliminado=False)
        for p in palabras:
            qs = qs.filter(clave__contains=p)
        resultados = [{"id": a.pk, "texto": a.nombre, **_datos_aop(a)}
                      for a in qs.select_related("representante", "consultor").prefetch_related("municipios")[:15]]
    elif que == "persona":
        qs = Persona.objects.filter(nombre__icontains=q).values_list("nombre", flat=True).distinct().order_by("nombre")
        resultados = [{"texto": n} for n in qs[:15]]
    elif que == "proyecto" and "proyecto" in tabla.columnas_permitidas(request.user):
        qs = Proyecto.objects.vigentes().filter(Q(codigo__icontains=q) | Q(nombre__icontains=q))
        resultados = [{"id": p.pk, "texto": f"{p.codigo} – {p.nombre}"} for p in qs.order_by("codigo")[:15]]
    else:
        resultados = []
    return JsonResponse({"resultados": resultados})


def _datos_aop(aop):
    d = DatosAOP.iniciales(aop)
    d["municipios"] = [m.pk for m in d["municipios"]]
    d["tramites"] = aop.tramites.filter(eliminado=False).count()
    return d
