"""
Control de sesiones y auditoría de accesos (con las sesiones de Django, sin tablas de la app anterior).

- Registra ingresos, salidas, intentos fallidos, cambios y restablecimientos de contraseña (`Acceso`).
- Obliga a cambiar la contraseña en el primer ingreso y después de un restablecimiento (`CambioDeClaveObligatorio`).
- /usuarios/accesos/: historial de accesos y sesiones abiertas (con «Cerrar sesión»).
  El superusuario ve todo; cada administrador, solo los usuarios que gestiona.
"""

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import signals, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.views import LoginView
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.dispatch import receiver
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import alcance, seguridad
from .models import Acceso, Usuario


def ip_de(request):
    """IP del cliente. Detrás del proxy (Caddy) llega en X-Forwarded-For: el último valor lo agrega el proxy."""
    if request is None:
        return None
    reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = reenviada.split(",")[-1].strip() if reenviada else request.META.get("REMOTE_ADDR")
    return ip or None


def registrar(evento, request=None, usuario=None, nombre="", actor=None, sesion="", motivo=""):
    Acceso.objects.create(motivo=motivo[:300],
        evento=evento, usuario=usuario, nombre_usuario=(nombre or getattr(usuario, "username", ""))[:150], actor=actor,
        ip=ip_de(request), navegador=(request.META.get("HTTP_USER_AGENT", "") if request else "")[:300],
        sesion=sesion or (request.session.session_key or "" if request is not None and hasattr(request, "session") else ""))


@receiver(signals.user_logged_in)
def _ingreso(sender, request, user, **kwargs):
    registrar(Acceso.INGRESO, request, user)


@receiver(signals.user_logged_out)
def _salida(sender, request, user, **kwargs):
    if user is not None:
        registrar(Acceso.SALIDA, request, user)


@receiver(signals.user_login_failed)
def _fallido(sender, credentials, request=None, **kwargs):
    # Solo se guarda el nombre si es de un usuario real: lo que se escribe en un intento fallido puede ser
    # una contraseña puesta por error en el campo de usuario, y no debe quedar en el registro.
    usuario = Usuario.objects.filter(username=credentials.get("username", "")).first()
    registrar(Acceso.FALLIDO, request, usuario, nombre=usuario.username if usuario else "(desconocido)", sesion="-")


# ---------------------------------------------------------------- ingreso: límite de intentos y segundo paso


class FormIngreso(AuthenticationForm):
    codigo = forms.CharField(label="Código de verificación", required=False, max_length=12, strip=True)

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.totp_activo:
            return
        paso = seguridad.verificar_codigo(user.totp_secreto, self.cleaned_data.get("codigo", ""), user.totp_ultimo_paso)
        if paso is None:
            registrar(Acceso.FALLIDO, self.request, user, sesion="-")  # cuenta para el límite de intentos
            raise ValidationError("Código de verificación incorrecto o vencido.", code="codigo")
        Usuario.objects.filter(pk=user.pk).update(totp_ultimo_paso=paso)


class VistaIngreso(LoginView):
    form_class = FormIngreso
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        if seguridad.bloqueado(request, request.POST.get("username", "")):
            # Sin validar el formulario: así ni siquiera se comprueba la contraseña mientras dure el bloqueo.
            contexto = self.get_context_data(
                form=self.form_class(request=request),
                mensaje_ingreso="Demasiados intentos. Espere unos minutos e intente de nuevo.")
            return self.render_to_response(contexto, status=429)
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        form = contexto.get("form")
        if form is not None and form.is_bound:
            for error in form.non_field_errors().as_data():
                if error.code in ("codigo", "bloqueado"):
                    contexto["mensaje_ingreso"] = error.message
        return contexto


@login_required
def verificacion(request):
    """Activar o desactivar la verificación en dos pasos (TOTP) de la cuenta propia."""
    u = request.user
    if request.method == "POST" and request.POST.get("accion") == "desactivar":
        paso = seguridad.verificar_codigo(u.totp_secreto, request.POST.get("codigo", ""), u.totp_ultimo_paso)
        if u.totp_activo and paso is not None:
            Usuario.objects.filter(pk=u.pk).update(totp_activo=False, totp_secreto="", totp_ultimo_paso=0)
            registrar(Acceso.DOS_PASOS_DESACTIVADO, request, u)
            messages.success(request, "Verificación en dos pasos desactivada.")
            return redirect("core:mi_cuenta")
        messages.error(request, "Código incorrecto o vencido.")
        return redirect("core:verificacion")
    if u.totp_activo:
        return render(request, "core/verificacion.html", {"activa": True, "obligatoria": False})
    secreto = request.session.get("totp_pendiente") or seguridad.generar_secreto()
    request.session["totp_pendiente"] = secreto
    if request.method == "POST":
        paso = seguridad.verificar_codigo(secreto, request.POST.get("codigo", ""))
        if paso is not None:
            Usuario.objects.filter(pk=u.pk).update(totp_secreto=secreto, totp_activo=True, totp_ultimo_paso=paso)
            request.session.pop("totp_pendiente", None)
            registrar(Acceso.DOS_PASOS_ACTIVADO, request, u)
            messages.success(request, "Verificación en dos pasos activada. Desde ahora se le pedirá un código al ingresar.")
            return redirect(alcance.pagina_inicio(u))
        messages.error(request, "Código incorrecto. Revise que la hora del teléfono sea la correcta e intente de nuevo.")
    return render(request, "core/verificacion.html", {
        "activa": False, "obligatoria": settings.EXIGIR_2FA and seguridad.es_privilegiado(u),
        "secreto": seguridad.secreto_legible(secreto), "uri": seguridad.uri_otpauth(secreto, u.username)})


# ---------------------------------------------------------------- contraseña obligatoria


class CambioDeClaveObligatorio:
    """Con `debe_cambiar_clave`, todo lleva a «Cambiar contraseña» (menos salir y los archivos estáticos)."""

    LIBRES = ("/static/", "/media/", "/salud/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, "user", None)
        if u is not None and u.is_authenticated and u.debe_cambiar_clave and not request.path.startswith(self.LIBRES) \
                and request.path not in (reverse("core:cambiar_clave"), reverse("core:salir")):
            if request.path.startswith("/visor/api/") or "application/json" in request.headers.get("Accept", ""):
                return JsonResponse({"error": "Debe cambiar su contraseña antes de continuar."}, status=403)
            return redirect("core:cambiar_clave")
        return self.get_response(request)


class FormCambioClave(PasswordChangeForm):
    def clean(self):
        datos = super().clean()
        nueva = datos.get("new_password1")
        if nueva and self.user.check_password(nueva):
            raise ValidationError("La contraseña nueva tiene que ser distinta de la actual.")
        return datos


@login_required
def cambiar_clave(request):
    obligatorio = request.user.debe_cambiar_clave
    form = FormCambioClave(request.user, request.POST or None)
    for campo, etiqueta in (("old_password", "Contraseña actual"), ("new_password1", "Contraseña nueva"),
                            ("new_password2", "Repetir la contraseña nueva")):
        form.fields[campo].label = etiqueta
    if obligatorio:
        form.fields["old_password"].label = "Contraseña que le dieron"
    if request.method == "POST" and form.is_valid():
        usuario = form.save(commit=False)
        usuario.debe_cambiar_clave = False
        usuario.save()
        anterior = request.session.session_key
        update_session_auth_hash(request, usuario)  # sigue con la sesión abierta (con otra clave de sesión)
        Acceso.objects.filter(sesion=anterior).update(sesion=request.session.session_key)
        registrar(Acceso.CAMBIO_CLAVE, request, usuario)
        messages.success(request, "Contraseña cambiada.")
        return redirect(alcance.pagina_inicio(usuario))
    return render(request, "registration/cambiar_clave.html", {"form": form, "obligatorio": obligatorio})


# ---------------------------------------------------------------- auditoría


def _puede_auditar(usuario):
    if not (alcance.es_administrador(usuario) or alcance.administra_licencias(usuario)):
        raise PermissionDenied


def _auditables(editor):
    """Usuarios cuyos accesos ve el editor: todos (superusuario) o los que gestiona."""
    from .usuarios import usuarios_que_gestiona

    return Usuario.objects.all() if editor.is_superuser else usuarios_que_gestiona(editor)


def sesiones_abiertas(usuarios=None):
    """[(usuario, Session, último ingreso con esa sesión)] de las sesiones vigentes."""
    ids = None if usuarios is None else {str(pk) for pk in usuarios.values_list("pk", flat=True)}
    abiertas = []
    for s in Session.objects.filter(expire_date__gt=timezone.now()):
        uid = s.get_decoded().get("_auth_user_id")
        if uid and (ids is None or uid in ids):
            abiertas.append((uid, s))
    por_id = Usuario.objects.in_bulk([int(uid) for uid, _ in abiertas])
    ingresos = {a.sesion: a for a in Acceso.objects.filter(evento=Acceso.INGRESO, sesion__in=[s.session_key for _, s in abiertas])}
    filas = [(por_id.get(int(uid)), s, ingresos.get(s.session_key)) for uid, s in abiertas]
    return sorted((f for f in filas if f[0]), key=lambda f: f[2].fecha if f[2] else f[1].expire_date, reverse=True)


@login_required
def accesos(request):
    _puede_auditar(request.user)
    usuarios = _auditables(request.user)
    qs = Acceso.objects.select_related("usuario", "actor")
    if not request.user.is_superuser:
        qs = qs.filter(usuario__in=usuarios)
    filtros = {k: request.GET.get(k, "").strip() for k in ("usuario", "evento", "desde", "hasta", "ip")}
    if filtros["usuario"]:
        qs = qs.filter(nombre_usuario__icontains=filtros["usuario"])
    if filtros["evento"] in dict(Acceso.EVENTOS):
        qs = qs.filter(evento=filtros["evento"])
    if filtros["ip"]:
        qs = qs.filter(ip=filtros["ip"]) if _ip_valida(filtros["ip"]) else qs.none()
    for campo, lookup in (("desde", "fecha__date__gte"), ("hasta", "fecha__date__lte")):
        if filtros[campo]:
            try:
                qs = qs.filter(**{lookup: filtros[campo]})
            except ValidationError:
                filtros[campo] = ""
    pagina = Paginator(qs, 100).get_page(request.GET.get("pagina"))
    return render(request, "core/accesos.html", {
        "pagina": pagina, "filtros": filtros, "eventos": Acceso.EVENTOS,
        "abiertas": sesiones_abiertas(None if request.user.is_superuser else usuarios),
        "sesion_actual": request.session.session_key,
    })


def _ip_valida(texto):
    from ipaddress import ip_address

    try:
        ip_address(texto)
        return True
    except ValueError:
        return False


@login_required
@require_POST
def cerrar_sesion(request, clave):
    """Cierra una sesión abierta de otro usuario (p. ej. una computadora compartida que quedó con la sesión)."""
    _puede_auditar(request.user)
    abiertas = sesiones_abiertas(None if request.user.is_superuser else _auditables(request.user))
    fila = next((f for f in abiertas if f[1].session_key == clave), None)
    if fila is None or clave == request.session.session_key:
        messages.error(request, "Esa sesión ya no está abierta (o es la suya: use «Salir»).")
    else:
        fila[1].delete()
        registrar(Acceso.SESION_CERRADA, request, fila[0], actor=request.user, sesion=clave)
        messages.success(request, f"Se cerró la sesión de «{fila[0]}».")
    return redirect("core:accesos")
