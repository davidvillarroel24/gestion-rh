"""
Gestión de usuarios (/usuarios/): crear, asignar rol y área (unidades o municipios), activar/desactivar y
restablecer la contraseña.

- El superusuario gestiona a todos. Cada administrador gestiona **solo los usuarios que él creó**, y solo
  dentro de lo suyo: el Administrador «de área» (con unidades asignadas) crea técnicos y administradores de
  esas unidades o de una parte de ellas; el Administrador de licencias, usuarios de licencias.
- La contraseña la pone quien crea el usuario; al primer ingreso el usuario la cambia (debe_cambiar_clave).
  Restablecerla solo puede quien lo creó (o el superusuario), y también obliga a cambiarla.
- Los usuarios no se borran: se desactivan (quedan en la auditoría).
"""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from territorio.models import Municipio

from . import alcance, roles
from .accesos import registrar
from .models import Acceso, Unidad, Usuario

# Roles que necesitan entrar a la administración de Django (ahí se editan proyectos y catálogos).
SIN_ADMINISTRACION = {roles.CONSULTA}
# Lo que asigna un Administrador de área: dentro de sus unidades (Encargado municipal y Consulta ven todas las áreas).
ROLES_DE_AREA = {roles.ADMINISTRADOR, roles.TECNICO}


def puede_restablecer(editor, usuario):
    return editor.is_superuser or (usuario.creado_por_id == editor.pk and usuario.pk != editor.pk)


class UsuarioForm(forms.ModelForm):
    # Dos accesos independientes (D32): proyectos con mapa y licencias ambientales. Con uno, el usuario entra
    # directo a lo suyo al iniciar sesión; con los dos, al visor (con el botón de Licencias).
    rol = forms.ModelChoiceField(Group.objects.none(), required=False, label="Rol en proyectos (visor)",
                                 empty_label="Sin acceso a proyectos")
    rol_licencias = forms.ModelChoiceField(Group.objects.filter(name__in=alcance.ROLES_LICENCIAS).order_by("name"),
                                           required=False, label="Rol en licencias ambientales",
                                           empty_label="Sin acceso a licencias")
    contrasena = forms.CharField(label="Contraseña inicial", required=False, strip=False,
                                 widget=forms.PasswordInput(render_value=False),
                                 help_text="Désela al usuario: al ingresar por primera vez el sistema le pide una nueva.")
    contrasena2 = forms.CharField(label="Repetir contraseña", required=False, strip=False, widget=forms.PasswordInput)
    motivo_estado = forms.CharField(label="Motivo", max_length=300, required=False,
                                    help_text="Obligatorio al desactivar o reactivar la cuenta: queda en la auditoría.")

    class Meta:
        model = Usuario
        fields = ["first_name", "last_name", "username", "email", "is_active", "unidades", "municipios"]
        labels = {"is_active": "Activo (puede ingresar)", "unidades": "Áreas que gestiona",
                  "municipios": "Municipios que atiende"}
        help_texts = {"username": "Con este nombre ingresa al sistema.",
                      "unidades": "Técnico de unidad: solo ve y edita los proyectos de estas áreas. Administrador: "
                                  "con áreas, solo administra esas áreas (y crea usuarios de ellas); sin áreas, todo.",
                      "municipios": "Encargado municipal: solo ve los proyectos de estos municipios."}
        widgets = {"unidades": forms.CheckboxSelectMultiple, "municipios": forms.CheckboxSelectMultiple}

    def __init__(self, *args, editor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.estado_inicial = bool(self.instance.pk and self.instance.is_active)
        self.editor = editor
        self.fields["first_name"].required = True
        # Solo el superusuario (o un Administrador de licencias) asigna acceso a licencias; el Administrador de
        # proyectos no administra licencias (D32): el campo no se muestra y lo que tenga el usuario se conserva.
        self.asigna_licencias = bool(editor and alcance.administra_licencias(editor))
        self.asigna_proyectos = bool(editor and alcance.es_administrador(editor))
        self.areas = alcance.areas_administradas(editor) if editor else None
        if not self.asigna_licencias:
            self.fields.pop("rol_licencias")
        if not self.asigna_proyectos:
            for campo in ("rol", "unidades", "municipios"):
                self.fields.pop(campo)
        else:
            nombres = ROLES_DE_AREA if self.areas else alcance.ROLES_PROYECTOS
            self.fields["rol"].queryset = Group.objects.filter(name__in=nombres).order_by("name")
            if self.areas:
                self.fields["unidades"].queryset = Unidad.objects.filter(pk__in=[u.pk for u in self.areas]).order_by("nombre")
                self.fields.pop("municipios")
            else:
                self.fields["unidades"].queryset = Unidad.objects.filter(activo=True).order_by("nombre")
                self.fields["municipios"].queryset = Municipio.objects.order_by("nombre")
        if self.instance.pk:
            grupos = self.instance.groups
            if "rol" in self.fields:
                self.fields["rol"].initial = grupos.filter(name__in=alcance.ROLES_PROYECTOS).first()
            if "rol_licencias" in self.fields:
                self.fields["rol_licencias"].initial = grupos.filter(name__in=alcance.ROLES_LICENCIAS).first()
            if editor and puede_restablecer(editor, self.instance):
                self.fields["contrasena"].label = "Contraseña nueva"
                self.fields["contrasena"].help_text = ("Déjela vacía para no cambiarla. Si la cambia, el usuario "
                                                       "tendrá que poner una suya al ingresar.")
            elif editor and editor.pk == self.instance.pk:
                for campo in ("contrasena", "contrasena2"):  # la suya la cambia en «Cambiar contraseña»
                    self.fields.pop(campo)
            else:
                for campo in ("contrasena", "contrasena2"):
                    self.fields.pop(campo)
        else:
            self.fields["contrasena"].required = True
            self.fields["contrasena2"].required = True

    @property
    def restablece(self):
        return "contrasena" in self.fields

    def clean(self):
        datos = super().clean()
        rol = datos.get("rol")
        rol_lic = datos.get("rol_licencias")
        actuales = set(self.instance.groups.values_list("name", flat=True)) if self.instance.pk else set()
        tendra_proyectos = bool(rol) if "rol" in self.fields else bool(actuales & alcance.ROLES_PROYECTOS)
        tendra_licencias = bool(rol_lic) if "rol_licencias" in self.fields else bool(actuales & alcance.ROLES_LICENCIAS)
        if not (tendra_proyectos or tendra_licencias) and not self.instance.is_superuser:
            campo = "rol" if "rol" in self.fields else "rol_licencias"
            self.add_error(campo, "Elija al menos un acceso: proyectos (visor) o licencias.")
        # Áreas y municipios solo valen para los roles que los usan (si quedaron marcados de antes, se quitan).
        if "rol" in self.fields:
            nombre_rol = rol.name if rol else ""
            if nombre_rol not in (roles.TECNICO, roles.ADMINISTRADOR):
                datos["unidades"] = Unidad.objects.none()
            if nombre_rol != roles.ENCARGADO_MUNICIPAL and "municipios" in self.fields:
                datos["municipios"] = Municipio.objects.none()
        if rol and rol.name == roles.TECNICO and not datos.get("unidades"):
            self.add_error("unidades", "Un técnico de unidad necesita al menos un área.")
        if rol and rol.name == roles.ADMINISTRADOR and self.areas and not datos.get("unidades"):
            self.add_error("unidades", "Elija las áreas que administrará (solo puede darle las suyas o una parte).")
        if rol and rol.name == roles.ENCARGADO_MUNICIPAL and not datos.get("municipios"):
            self.add_error("municipios", "Un encargado municipal necesita al menos un municipio.")
        self.cambio_estado = None
        if self.instance.pk and "is_active" in datos and bool(datos["is_active"]) != self.estado_inicial:
            self.cambio_estado = Acceso.CUENTA_REACTIVADA if datos["is_active"] else Acceso.CUENTA_DESACTIVADA
            if not (datos.get("motivo_estado") or "").strip():
                self.add_error("motivo_estado", "Escriba por qué se " + ("reactiva" if datos["is_active"] else "desactiva")
                               + " la cuenta.")
        if self.instance.pk and self.instance == self.editor:
            if not datos.get("is_active"):
                self.add_error("is_active", "No puede desactivar su propio usuario.")
            if "rol" in self.fields and (not rol or rol.name != roles.ADMINISTRADOR) and not self.editor.is_superuser \
                    and roles.ADMINISTRADOR in actuales:
                self.add_error("rol", "No puede quitarse a sí mismo el rol de Administrador.")
            if "rol_licencias" in self.fields and (not rol_lic or rol_lic.name != roles.ADMIN_LICENCIAS) \
                    and not self.editor.is_superuser and roles.ADMIN_LICENCIAS in actuales:
                self.add_error("rol_licencias", "No puede quitarse a sí mismo el rol de Administrador de licencias.")
        clave, clave2 = datos.get("contrasena"), datos.get("contrasena2")
        if clave or clave2:
            if clave != clave2:
                self.add_error("contrasena2", "Las contraseñas no coinciden.")
            else:
                try:
                    validate_password(clave, self.instance)
                except ValidationError as e:
                    self.add_error("contrasena", e)
        return datos

    def save(self, commit=True):
        usuario = super().save(commit=False)
        nuevo = usuario.pk is None
        self.clave_cambiada = bool(self.cleaned_data.get("contrasena"))
        if nuevo:
            usuario.creado_por = self.editor
        if self.clave_cambiada:
            usuario.set_password(self.cleaned_data["contrasena"])
            # Quien recibe una contraseña de otro la cambia al ingresar (el superusuario que cambia la suya, no).
            usuario.debe_cambiar_clave = usuario.pk != self.editor.pk
        usuario.save()
        self.save_m2m()
        # Cada acceso reemplaza solo los roles de su tipo; lo que este editor no puede asignar se conserva.
        for campo, tipo in (("rol", alcance.ROLES_PROYECTOS), ("rol_licencias", alcance.ROLES_LICENCIAS)):
            if campo in self.fields:
                usuario.groups.remove(*usuario.groups.filter(name__in=tipo))
                if self.cleaned_data.get(campo):
                    usuario.groups.add(self.cleaned_data[campo])
        # Administración de Django: solo roles de proyectos que editan (los de licencias trabajan en /licencias/).
        nombres = set(usuario.groups.values_list("name", flat=True))
        usuario.is_staff = usuario.is_superuser or bool(nombres & (alcance.ROLES_PROYECTOS - SIN_ADMINISTRACION))
        usuario.save(update_fields=["is_staff"])
        return usuario


def _solo_administrador(request):
    """Entran el Administrador (proyectos), el Administrador de licencias y el superusuario."""
    if not (alcance.es_administrador(request.user) or alcance.administra_licencias(request.user)):
        raise PermissionDenied


def usuarios_que_gestiona(editor):
    """El superusuario, todos; cualquier otro administrador, solo los que creó."""
    if editor.is_superuser:
        return Usuario.objects.all()
    return Usuario.objects.filter(creado_por=editor, is_superuser=False)


@login_required
def lista(request):
    _solo_administrador(request)
    usuarios = (usuarios_que_gestiona(request.user).select_related("creado_por")
                .prefetch_related("groups", "unidades", "municipios").order_by("-is_active", "first_name", "username"))
    q = request.GET.get("q", "").strip()
    if q:
        usuarios = usuarios.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                                   | Q(email__icontains=q))
    rol = request.GET.get("rol", "")
    if rol:
        usuarios = usuarios.filter(groups__name=rol)
    estado = request.GET.get("estado", "")
    if estado in ("activos", "inactivos"):
        usuarios = usuarios.filter(is_active=estado == "activos")
    lista_roles = sorted(alcance.ROLES_LICENCIAS) if not alcance.es_administrador(request.user) else list(roles.ROLES)
    return render(request, "core/usuarios.html", {
        "usuarios": usuarios.distinct(), "roles": lista_roles, "q": q, "rol": rol, "estado": estado,
        "areas": alcance.areas_administradas(request.user)})


@login_required
def formulario(request, pk=None):
    _solo_administrador(request)
    usuario = get_object_or_404(usuarios_que_gestiona(request.user), pk=pk) if pk else None
    form = UsuarioForm(request.POST or None, instance=usuario, editor=request.user)
    if request.method == "POST" and form.is_valid():
        guardado = form.save()
        if form.cambio_estado:
            registrar(form.cambio_estado, request, guardado, actor=request.user, sesion="-",
                      motivo=form.cleaned_data["motivo_estado"].strip())
        if usuario and form.clave_cambiada and guardado != request.user:
            registrar(Acceso.CLAVE_RESTABLECIDA, request, guardado, actor=request.user, sesion="-")
            messages.success(request, f"Contraseña de «{guardado}» restablecida: al ingresar tendrá que poner una nueva.")
        else:
            messages.success(request, f"Usuario «{guardado}» {'actualizado' if usuario else 'creado'}."
                             + ("" if usuario else " Al ingresar por primera vez tendrá que cambiar la contraseña."))
        return redirect("core:usuarios")
    accesos = usuario.accesos.select_related("actor")[:15] if usuario else []
    return render(request, "core/usuario_form.html", {
        "form": form, "usuario": usuario, "tecnico": roles.TECNICO, "encargado": roles.ENCARGADO_MUNICIPAL,
        "administrador": roles.ADMINISTRADOR, "accesos": accesos,
        "campos_datos": [form[n] for n in ("first_name", "last_name", "username", "email")],
        "nombres_rol": {str(g.pk): g.name for g in form.fields["rol"].queryset} if "rol" in form.fields else {},
    })


class MiCuentaForm(forms.ModelForm):
    """Lo que cada uno completa de sí mismo. Rol, áreas y estado los cambia quien lo creó."""

    class Meta:
        model = Usuario
        fields = ["first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True


@login_required
def mi_cuenta(request):
    form = MiCuentaForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Datos guardados.")
        return redirect("core:mi_cuenta")
    u = request.user
    return render(request, "core/mi_cuenta.html", {
        "form": form, "roles_usuario": u.groups.values_list("name", flat=True),
        "unidades": u.unidades.all(), "municipios": u.municipios.all()})
