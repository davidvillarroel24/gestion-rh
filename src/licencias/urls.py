from django.urls import path

from . import api_intercambio, edicion, importacion, views

app_name = "licencias"

urlpatterns = [
    path("api/intercambio/identidad/", api_intercambio.identidad, name="api_identidad"),
    path("api/intercambio/perfil/", api_intercambio.perfil, name="api_perfil_intercambio"),
    path("api/intercambio/tramites/", api_intercambio.consultar_tramites, name="api_consultar_tramites"),
    path("api/intercambio/validar/", api_intercambio.validar_paquete_api, name="api_validar_paquete"),
    path("api/intercambio/aplicar/", api_intercambio.aplicar_paquete_api, name="api_aplicar_paquete"),
    path("api/intercambio/aplicar-cifrado/", api_intercambio.aplicar_paquete_cifrado_api,
         name="api_aplicar_paquete_cifrado"),
    path("api/intercambio/exportar-cifrado/", api_intercambio.exportar_paquete_cifrado_api,
         name="api_exportar_paquete_cifrado"),
    path("movil/", views.movil, name="movil"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("", views.inicio, name="inicio"),
    path("pegar/revisar/", importacion.pegar_revisar, name="pegar_revisar"),
    path("pegar/guardar/", importacion.pegar_guardar, name="pegar_guardar"),
    path("importar/", importacion.importar, name="importar"),
    path("importar/<int:pk>/", importacion.importacion, name="importacion"),
    path("importar/<int:pk>/revertir/", importacion.revertir_importacion, name="revertir_importacion"),
    path("importar/<int:pk>/descartar/", importacion.descartar_importacion, name="descartar_importacion"),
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
    path("columnas/", views.columnas, name="columnas"),
    path("excel/", views.excel, name="excel"),
]
