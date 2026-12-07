from django.contrib.auth import views as auth_views
from django.urls import path

from . import accesos, catalogos, usuarios, views

app_name = "core"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("ingresar/", accesos.VistaIngreso.as_view(), name="ingresar"),
    path("salir/", auth_views.LogoutView.as_view(), name="salir"),
    path("cambiar-clave/", accesos.cambiar_clave, name="cambiar_clave"),
    path("verificacion/", accesos.verificacion, name="verificacion"),
    path("mi-cuenta/", usuarios.mi_cuenta, name="mi_cuenta"),
    path("usuarios/", usuarios.lista, name="usuarios"),
    path("usuarios/nuevo/", usuarios.formulario, name="usuario_nuevo"),
    path("usuarios/<int:pk>/", usuarios.formulario, name="usuario"),
    path("usuarios/accesos/", accesos.accesos, name="accesos"),
    path("usuarios/accesos/cerrar/<str:clave>/", accesos.cerrar_sesion, name="cerrar_sesion"),
    path("catalogos/<slug:nombre>/", catalogos.catalogo, name="catalogo"),
    path("salud/", views.salud, name="salud"),
    path("logos/<int:pk>/", views.logo, name="logo"),
]
