"""
Configuración de Gestión RH (SDMAyRH).

Todo lo que cambia entre la PC y el VPS viene de variables de entorno
(deploy/.env + docker-compose); no hay archivos de settings separados.
"""

import ctypes
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def cargar_env(ruta):
    """Lee deploy/.env al correr fuera de Docker (en Docker lo inyecta compose).
    No pisa variables que ya estén definidas en el entorno."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip("\"'"))


cargar_env(BASE_DIR.parent / "deploy" / ".env")


def env_list(nombre, por_defecto=""):
    return [v.strip() for v in os.environ.get(nombre, por_defecto).split(",") if v.strip()]


DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"

DATA_UPLOAD_MAX_MEMORY_SIZE = 4 * 1024 * 1024

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Falta DJANGO_SECRET_KEY (ver deploy/.env.example).")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
# iniciar-servidor.bat (runserver + Caddy en :8443) pasa la IP de la PC: se suma a lo del .env.
if _ip := os.environ.get("IP_SERVIDOR", "").strip():
    ALLOWED_HOSTS += [h for h in (_ip, "localhost") if h not in ALLOWED_HOSTS]
    CSRF_TRUSTED_ORIGINS += [o for o in (f"https://{_ip}:8443", "https://localhost:8443") if o not in CSRF_TRUSTED_ORIGINS]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    "simple_history",
    "core",
    "territorio",
    "proyectos",
    "visor",
    "importador",
    "reportes",
    "licencias",
]

# Usuario propio (con unidades y municipios asignados). Definido desde el inicio:
# Django no permite cambiarlo después sin rehacer la base.
AUTH_USER_MODEL = "core.Usuario"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Primer ingreso o contraseña restablecida: lleva a «Cambiar contraseña» antes que a nada.
    "core.accesos.CambioDeClaveObligatorio",
    # Quien administra debe tener la verificación en dos pasos (si DJANGO_EXIGIR_2FA=1).
    "core.seguridad.ExigirDosPasos",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Permissions-Policy y Content-Security-Policy (esta última en modo informe, ver core/seguridad.py).
    "core.seguridad.CabecerasSeguridad",
    # Auditoría: registra qué usuario hizo cada cambio.
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.contexto.roles",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": os.environ.get("POSTGRES_DB", "gestionrh"),
        "USER": os.environ.get("POSTGRES_USER", "gestionrh"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    # 12 caracteres: la línea base que pide AGETIC en su norma técnica de hosting.
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es"
TIME_ZONE = "America/La_Paz"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # El de WhiteNoise sin seguir los sourceMappingURL de static/vendor (ver core/estaticos.py).
    "staticfiles": {"BACKEND": "core.estaticos.Estaticos"},
}

# Documentos subidos. No se sirven como estáticos públicos: se descargan
# a través de una vista de Django que verifica permisos.
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# En Docker las librerías se encuentran solas. Solo hace falta indicarlas
# si se corre Django fuera de Docker (ej. Windows con las DLL de QGIS).
if os.environ.get("GDAL_LIBRARY_PATH"):
    GDAL_LIBRARY_PATH = os.environ["GDAL_LIBRARY_PATH"]
    # Usar también los datos de PROJ/GDAL de esa misma instalación. Si no, gana lo
    # que haya dejado otro programa en las variables globales (el instalador de
    # PostGIS para Windows deja PROJ_LIB con un proj.db más viejo -> "OGR failure").
    _raiz = Path(GDAL_LIBRARY_PATH).resolve().parents[1]
    # QGIS, el PostgreSQL con PostGIS y ArcGIS Pro guardan estos datos en carpetas distintas.
    _arcgis = _raiz / "Resources" / "pedata" / "gdaldata"
    for _variables, _carpetas in (
        (("PROJ_DATA", "PROJ_LIB"), [_arcgis, _raiz / "share" / "proj", *sorted(_raiz.glob("share/contrib/postgis-*/proj"))]),
        (("GDAL_DATA",), [_arcgis, _raiz / "apps" / "gdal" / "share" / "gdal", _raiz / "gdal-data"]),
    ):
        for _carpeta in [c for c in _carpetas if c.is_dir()][-1:]:
            for _variable in _variables:
                os.environ[_variable] = str(_carpeta)
                if os.name == "nt":
                    # Las DLL de PostGIS usan msvcrt, que no ve los cambios de os.environ.
                    ctypes.cdll.msvcrt._wputenv_s(_variable, str(_carpeta))
if os.environ.get("GEOS_LIBRARY_PATH"):
    GEOS_LIBRARY_PATH = os.environ["GEOS_LIBRARY_PATH"]

# Mapas base del visor (D19: gratuitos). Para cambiar de proveedor se edita esta
# lista; el primero es el predeterminado. Respetar la política de uso de cada uno.
MAPAS_BASE = [
    {"id": "osm", "nombre": "OpenStreetMap", "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
     "atribucion": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>', "max_zoom": 19},
    {"id": "topo", "nombre": "Relieve (OpenTopoMap)", "url": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
     "atribucion": '&copy; OpenStreetMap, SRTM | &copy; <a href="https://opentopomap.org">OpenTopoMap</a> (CC-BY-SA)',
     "max_zoom": 17},
    # Imagen satelital reciente y sin clave: mosaico anual sin nubes de Sentinel-2 (10 m por píxel; nítido hasta
    # ~1:20.000). Licencia CC BY-NC-SA 4.0 (uso no comercial, con esta atribución). Cada año sale una versión nueva:
    # para actualizar, cambiar el año en la URL (verificar antes que ya exista).
    {"id": "sentinel", "nombre": "Satélite 2025 (Sentinel-2)",
     "url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/g/{z}/{y}/{x}.jpg",
     "atribucion": '<a href="https://s2maps.eu">Sentinel-2 cloudless – s2maps.eu</a> by EOX IT Services GmbH '
                   "(contiene datos modificados de Copernicus Sentinel 2025)", "max_zoom": 17},
    # Más detalle (submétrico) pero con fechas de captura que varían por zona y pueden ser antiguas.
    {"id": "satelite", "nombre": "Satélite detallado (Esri)",
     "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
     "atribucion": "Tiles &copy; Esri", "max_zoom": 19},
]
# Se quitaron «Claro» y «Oscuro» (CARTO): desde 2026 piden clave de API.

# Licencias: las importaciones (y reversiones) con más filas que esto siguen en segundo plano (la página se
# corta a los 120 s de gunicorn y el historial completo tarda minutos).
LICENCIAS_SEGUNDO_PLANO_DESDE = 1500
# Unidad del visor a la que pertenecen los trámites y licencias ambientales (D46): la capa de licencias se muestra
# como parte de esa unidad y la ve quien ve esa unidad (además de los roles de licencias).
LICENCIAS_UNIDAD = os.environ.get("LICENCIAS_UNIDAD", "Fiscalización")

LOGIN_URL = "core:ingresar"
LOGIN_REDIRECT_URL = "core:inicio"  # redirige según el rol (core.alcance.pagina_inicio)
LOGOUT_REDIRECT_URL = "core:ingresar"

# OpenStreetMap bloquea los mosaicos pedidos sin cabecera Referer ("Access blocked").
# Django usa "same-origin" por defecto, que no la envía a otros sitios; con este
# valor (el estándar de los navegadores) se envía solo el dominio, nunca la ruta.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Detrás del proxy compartido (Caddy termina el HTTPS y avisa con X-Forwarded-Proto).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # HSTS: el navegador solo usará HTTPS con este dominio. Sin includeSubDomains ni preload a propósito:
    # el dominio se comparte con otros servicios y eso no se decide desde esta aplicación.
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SEGUNDOS", "31536000"))

X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# Sesión de una jornada (12 h), no las dos semanas por defecto de Django.
SESSION_COOKIE_AGE = int(os.environ.get("DJANGO_SESION_HORAS", "12")) * 3600

# Límite de intentos de ingreso (se cuentan en el registro de accesos).
LOGIN_VENTANA_MINUTOS = 15
LOGIN_MAX_INTENTOS_USUARIO = 5
LOGIN_MAX_INTENTOS_IP = 20

# Verificación en dos pasos: opcional (cada usuario la activa en Mi cuenta). Con DJANGO_EXIGIR_2FA=1 es obligatoria para quienes administran.
EXIGIR_2FA = os.environ.get("DJANGO_EXIGIR_2FA", "0") == "1"

# La política de contenido (CSP) empieza en modo informe; pasar a 0 cuando la consola del navegador salga limpia.
CSP_SOLO_INFORME = os.environ.get("DJANGO_CSP_SOLO_INFORME", "1") == "1"

# Cuánto se conservan los registros de acceso (IP y navegador). Ver «manage.py purgar_accesos».
ACCESOS_CONSERVAR_MESES = int(os.environ.get("DJANGO_ACCESOS_MESES", "12"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
