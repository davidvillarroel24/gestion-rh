"""
Seguridad de ingreso y de la respuesta HTTP.

- Verificación en dos pasos (TOTP, RFC 6238) sin dependencias externas: compatible con Google
  Authenticator, Microsoft Authenticator, FreeOTP, Aegis, etc.
- Límite de intentos de ingreso (por usuario y por IP), apoyado en el registro de `Acceso`.
- Cabeceras de seguridad (Permissions-Policy y Content-Security-Policy en modo informe).
- Obligar la verificación en dos pasos a quienes administran (se activa con DJANGO_EXIGIR_2FA=1).
"""

import base64
import hashlib
import hmac
import os
import struct
import time
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

PASO_SEGUNDOS = 30
DIGITOS = 6
EMISOR = "Gestion RH SDMAyRH"


# ---------------------------------------------------------------- TOTP


def generar_secreto():
    """Secreto aleatorio de 160 bits en base32 (el formato que piden las aplicaciones)."""
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _codigo(secreto, paso):
    clave = base64.b32decode(secreto + "=" * (-len(secreto) % 8), casefold=True)
    resumen = hmac.new(clave, struct.pack(">Q", paso), hashlib.sha1).digest()
    desplazamiento = resumen[-1] & 0x0F
    numero = struct.unpack(">I", resumen[desplazamiento:desplazamiento + 4])[0] & 0x7FFFFFFF
    return f"{numero % 10 ** DIGITOS:0{DIGITOS}d}"


def verificar_codigo(secreto, codigo, ultimo_paso=0, ahora=None):
    """Devuelve el paso de 30 s que coincide, o None. Acepta ±1 paso (relojes desfasados) y
    nunca un paso igual o anterior al último usado (un código sirve una sola vez)."""
    codigo = "".join((codigo or "").split())
    if not secreto or len(codigo) != DIGITOS or not codigo.isdigit():
        return None
    actual = int((time.time() if ahora is None else ahora) // PASO_SEGUNDOS)
    for paso in (actual - 1, actual, actual + 1):
        if paso > (ultimo_paso or 0) and hmac.compare_digest(_codigo(secreto, paso), codigo):
            return paso
    return None


def uri_otpauth(secreto, usuario):
    etiqueta = quote(f"{EMISOR}:{usuario}")
    return f"otpauth://totp/{etiqueta}?secret={secreto}&issuer={quote(EMISOR)}&digits={DIGITOS}&period={PASO_SEGUNDOS}"


def secreto_legible(secreto):
    return " ".join(secreto[i:i + 4] for i in range(0, len(secreto), 4))


def es_privilegiado(usuario):
    """Quienes administran usuarios, catálogos o licencias: los que más daño pueden hacer si les roban la cuenta."""
    from . import alcance

    return bool(usuario.is_superuser or alcance.es_administrador(usuario) or alcance.administra_licencias(usuario))


# ---------------------------------------------------------------- límite de intentos


def ip_del_pedido(request):
    from .accesos import ip_de

    return ip_de(request)


def intentos_recientes(request, nombre):
    """(fallos de esta IP, fallos de este usuario) dentro de la ventana de bloqueo."""
    from .models import Acceso, Usuario

    desde = timezone.now() - timedelta(minutes=settings.LOGIN_VENTANA_MINUTOS)
    fallidos = Acceso.objects.filter(evento=Acceso.FALLIDO, fecha__gte=desde)
    ip = ip_del_pedido(request)
    por_ip = fallidos.filter(ip=ip).count() if ip else 0
    usuario = Usuario.objects.filter(username__iexact=(nombre or "").strip()).first()
    por_usuario = fallidos.filter(usuario=usuario).count() if usuario else 0
    return por_ip, por_usuario


def bloqueado(request, nombre):
    por_ip, por_usuario = intentos_recientes(request, nombre)
    return por_ip >= settings.LOGIN_MAX_INTENTOS_IP or por_usuario >= settings.LOGIN_MAX_INTENTOS_USUARIO


# ---------------------------------------------------------------- middleware


class CabecerasSeguridad:
    """Permissions-Policy y Content-Security-Policy.

    La CSP va en modo *informe* (Report-Only): el navegador avisa en la consola lo que bloquearía, pero no
    bloquea nada. Cuando la consola salga limpia con el uso normal del visor, pasar a CSP_SOLO_INFORME=0."""

    POLITICA_PERMISOS = "geolocation=(self), camera=(), microphone=(), payment=(), usb=(), interest-cohort=()"
    CSP = ("default-src 'self'; "
           "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
           "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
           "form-action 'self'; frame-ancestors 'none'")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta.setdefault("Permissions-Policy", self.POLITICA_PERMISOS)
        cabecera = ("Content-Security-Policy-Report-Only" if settings.CSP_SOLO_INFORME else "Content-Security-Policy")
        respuesta.setdefault(cabecera, self.CSP)
        return respuesta


class ExigirDosPasos:
    """Con DJANGO_EXIGIR_2FA=1, quien administra debe activar la verificación en dos pasos antes de usar el sistema."""

    LIBRES = ("/static/", "/media/", "/salud/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, "user", None)
        if (settings.EXIGIR_2FA and u is not None and u.is_authenticated and not u.totp_activo
                and not request.path.startswith(self.LIBRES) and es_privilegiado(u)
                and request.path not in (reverse("core:verificacion"), reverse("core:salir"), reverse("core:cambiar_clave"))):
            if request.path.startswith("/visor/api/") or "application/json" in request.headers.get("Accept", ""):
                return JsonResponse({"error": "Active la verificación en dos pasos (Mi cuenta) para continuar."}, status=403)
            return redirect("core:verificacion")
        return self.get_response(request)
