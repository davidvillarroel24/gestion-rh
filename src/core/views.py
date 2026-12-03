from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect

from . import alcance
from .models import Logo


@login_required
def inicio(request):
    """Después del login (y en «/»): la página principal según el rol."""
    return redirect(alcance.pagina_inicio(request.user))


def salud(request):
    """Lo usa el healthcheck de Docker: responde 200 solo si la base y PostGIS contestan."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT postgis_version()")
            postgis = cursor.fetchone()[0]
    except Exception:
        return JsonResponse({"estado": "error", "detalle": "sin conexión a la base"}, status=503)
    return JsonResponse({"estado": "ok", "postgis": postgis})


TIPOS_LOGO = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}


@login_required
def logo(request, pk):
    """Imagen de un logotipo (para la imagen exportada del mapa y la vista previa en la administración)."""
    obj = get_object_or_404(Logo, pk=pk)
    extension = obj.imagen.name.rsplit(".", 1)[-1].lower()
    if extension not in TIPOS_LOGO:
        raise Http404
    respuesta = FileResponse(obj.imagen.open("rb"), content_type=TIPOS_LOGO[extension])
    respuesta["Cache-Control"] = "private, max-age=3600"
    return respuesta
