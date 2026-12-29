from django.apps import AppConfig


class LicenciasConfig(AppConfig):
    name = "licencias"
    verbose_name = "Licencias ambientales"

    def ready(self):
        # El contador de alertas de la barra está en caché: se borra cuando cambia algo que lo afecta.
        from django.db.models.signals import post_delete, post_save

        from . import alertas, models

        for modelo in (models.Tramite, models.Categoria, models.Feriado, models.ConfiguracionLicencias,
                       models.TipoDocumentoAmbiental, models.PrestamoCarpeta):
            post_save.connect(alertas.invalidar, sender=modelo, dispatch_uid=f"alertas-{modelo.__name__}-guardar")
            post_delete.connect(alertas.invalidar, sender=modelo, dispatch_uid=f"alertas-{modelo.__name__}-borrar")
