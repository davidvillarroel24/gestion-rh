"""Administración de Django para licencias: solo respaldo del superusuario. El área trabaja en /licencias/."""

from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from core.admin import CatalogoAdmin

from .models import (AOP, Categoria, ConfiguracionLicencias, Equivalencia, EventoIntercambioLicencias, Feriado,
                     EventoIntercambioRecibido, TipoDocumentoAmbiental, TipoIngreso, Tramite)

for modelo in (TipoDocumentoAmbiental, Categoria, TipoIngreso):
    admin.site.register(modelo, CatalogoAdmin)


@admin.register(AOP)
class AOPAdmin(SimpleHistoryAdmin):
    list_display = ["nombre", "representante", "consultor", "eliminado"]
    search_fields = ["nombre"]
    filter_horizontal = ["municipios"]
    raw_id_fields = ["representante", "consultor"]


@admin.register(Tramite)
class TramiteAdmin(SimpleHistoryAdmin):
    list_display = ["id", "numero", "aop", "tipo_documento", "fecha_presentacion", "categoria", "eliminado"]
    list_filter = ["tipo_documento", "categoria", "eliminado"]
    search_fields = ["numero", "numero_asignado", "aop__nombre"]
    raw_id_fields = ["aop", "proyecto"]


admin.site.register(Equivalencia, SimpleHistoryAdmin)
admin.site.register(Feriado)
admin.site.register(ConfiguracionLicencias, SimpleHistoryAdmin)


@admin.register(EventoIntercambioLicencias)
class EventoIntercambioLicenciasAdmin(admin.ModelAdmin):
    list_display = ["evento_id", "tipo", "registro_id", "ocurrido_en", "sede_origen", "actor"]
    list_filter = ["tipo", "sede_origen", "ocurrido_en"]
    search_fields = ["evento_id", "registro_id", "tramite__numero"]
    readonly_fields = [field.name for field in EventoIntercambioLicencias._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(EventoIntercambioRecibido)
class EventoIntercambioRecibidoAdmin(admin.ModelAdmin):
    list_display = ["evento_id", "registro_id", "estado", "recibido_en", "resuelto_en"]
    list_filter = ["estado", "recibido_en"]
    search_fields = ["evento_id", "registro_id", "detalle"]
    readonly_fields = [field.name for field in EventoIntercambioRecibido._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
