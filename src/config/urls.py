from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from proyectos.views import archivo_media

admin.site.site_header = "Gestión RH — SDMAyRH"
admin.site.site_title = "Gestión RH"
admin.site.index_title = "Administración"

urlpatterns = [
    # La pantalla de ingreso propia pide el código de verificación; la del admin de Django no.
    path("admin/login/", RedirectView.as_view(pattern_name="core:ingresar", query_string=True)),
    path("admin/", admin.site.urls),
    path("territorio/", include("territorio.urls")),
    path("proyectos/", include("proyectos.urls")),
    path("visor/", include("visor.urls")),
    path("importar/", include("importador.urls")),
    path("reportes/", include("reportes.urls")),
    path("licencias/", include("licencias.urls")),
    # Archivos subidos: siempre pasan por Django para verificar permisos (no son públicos).
    path("media/<path:ruta>", archivo_media, name="archivo_media"),
    path("", include("core.urls")),
]
