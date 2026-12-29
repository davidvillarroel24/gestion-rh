from django.urls import path

from . import carpetas, edicion, importacion, mapa, views

app_name = "licencias"

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("pegar/revisar/", importacion.pegar_revisar, name="pegar_revisar"),
    path("pegar/guardar/", importacion.pegar_guardar, name="pegar_guardar"),
    path("importar/", importacion.importar, name="importar"),
    path("importar/<int:pk>/", importacion.importacion, name="importacion"),
    path("importar/<int:pk>/revertir/", importacion.revertir_importacion, name="revertir_importacion"),
    path("importar/<int:pk>/descartar/", importacion.descartar_importacion, name="descartar_importacion"),
    path("importar/<int:pk>/aprobadas/", importacion.aprobadas, name="aprobadas"),
    path("importar/<int:pk>/otra-hoja/", importacion.otra_hoja, name="otra_hoja"),
    path("descargar-todo/", importacion.descargar_todo, name="descargar_todo"),
    path("nuevo/", edicion.nuevo, name="nuevo"),
    path("<int:pk>/", edicion.tramite, name="tramite"),
    path("<int:pk>/<str:accion>/", edicion.papelera, name="papelera"),
    path("aop/<int:pk>/", edicion.ficha_aop, name="aop"),
    path("buscar/", edicion.buscar, name="buscar"),
    path("revision/", views.revision_datos, name="revision"),
    path("alertas/", views.alertas, name="alertas"),
    path("configuracion/", views.configuracion, name="configuracion"),
    path("plazos/", views.plazos, name="plazos"),
    path("columnas/", views.columnas, name="columnas"),
    path("excel/", views.excel, name="excel"),
    path("mapa/", mapa.mapa, name="mapa"),
    path("carpetas/", carpetas.carpetas, name="carpetas"),
    path("carpetas/devolver/<int:pk>/", carpetas.devolver, name="devolver_carpeta"),
    path("aop/<int:pk>/prestar/", carpetas.prestar, name="prestar_carpeta"),
    path("aop/<int:pk>/hoja-biblioteca/", carpetas.hoja_biblioteca, name="hoja_biblioteca"),
    path("mapa/datos/", mapa.mapa_datos, name="mapa_datos"),
]
