# Esquema para perfiles configurables de intercambio PWA.

import django.db.models.deletion
import simple_history.models
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("licencias", "0003_preferencia_columnas"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PerfilIntercambioLicencias",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sede", models.CharField(choices=[("PLANTA-BAJA", "Planta baja"), ("PISO-4", "Piso 4"), ("PISO-3", "Piso 3")], max_length=20)),
                ("operacion", models.CharField(choices=[("CONSULTAR", "Consultar trámites"), ("CREAR", "Crear trámite"), ("SEGUIMIENTO", "Actualizar seguimiento")], max_length=20)),
                ("columnas_lectura", models.JSONField(default=list, help_text="Campos cuyos valores se pueden entregar al dispositivo.")),
                ("columnas_escritura", models.JSONField(default=list, help_text="Campos que esta operación puede crear o modificar.")),
                ("activa", models.BooleanField(default=True)),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
                ("rol", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="perfiles_intercambio_licencias", to="auth.group")),
            ],
            options={
                "verbose_name": "perfil de intercambio de licencias",
                "verbose_name_plural": "perfiles de intercambio de licencias",
                "ordering": ["sede", "operacion", "rol__name"],
                "constraints": [models.UniqueConstraint(fields=("rol", "sede", "operacion"), name="licencias_perfil_intercambio_unico")],
            },
        ),
        migrations.CreateModel(
            name="HistoricalPerfilIntercambioLicencias",
            fields=[
                ("id", models.BigIntegerField(auto_created=True, blank=True, db_index=True, verbose_name="ID")),
                ("sede", models.CharField(choices=[("PLANTA-BAJA", "Planta baja"), ("PISO-4", "Piso 4"), ("PISO-3", "Piso 3")], max_length=20)),
                ("operacion", models.CharField(choices=[("CONSULTAR", "Consultar trámites"), ("CREAR", "Crear trámite"), ("SEGUIMIENTO", "Actualizar seguimiento")], max_length=20)),
                ("columnas_lectura", models.JSONField(default=list, help_text="Campos cuyos valores se pueden entregar al dispositivo.")),
                ("columnas_escritura", models.JSONField(default=list, help_text="Campos que esta operación puede crear o modificar.")),
                ("activa", models.BooleanField(default=True)),
                ("actualizado_en", models.DateTimeField(blank=True, editable=False)),
                ("history_id", models.AutoField(primary_key=True, serialize=False)),
                ("history_date", models.DateTimeField(db_index=True)),
                ("history_change_reason", models.CharField(max_length=100, null=True)),
                ("history_type", models.CharField(choices=[("+", "Created"), ("~", "Changed"), ("-", "Deleted")], max_length=1)),
                ("history_user", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("rol", models.ForeignKey(blank=True, db_constraint=False, null=True, on_delete=django.db.models.deletion.DO_NOTHING, related_name="+", to="auth.group")),
            ],
            options={
                "verbose_name": "historical perfil de intercambio de licencias",
                "verbose_name_plural": "historical perfiles de intercambio de licencias",
                "ordering": ("-history_date", "-history_id"),
                "get_latest_by": ("history_date", "history_id"),
            },
            bases=(simple_history.models.HistoricalChanges, models.Model),
        ),
        migrations.CreateModel(
            name="ReferenciaTramiteIntercambio",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("instancia_externa", models.UUIDField()),
                ("sede_externa", models.CharField(choices=[("PLANTA-BAJA", "Planta baja"), ("PISO-4", "Piso 4"), ("PISO-3", "Piso 3")], max_length=20)),
                ("id_externo", models.PositiveBigIntegerField()),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("tramite", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="referencias_intercambio", to="licencias.tramite")),
            ],
            options={
                "verbose_name": "referencia externa de trámite",
                "verbose_name_plural": "referencias externas de trámites",
                "constraints": [models.UniqueConstraint(fields=("instancia_externa", "id_externo"), name="licencias_referencia_externa_unica")],
            },
        ),
        migrations.CreateModel(
            name="PaqueteIntercambioRecibido",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("paquete_id", models.UUIDField(unique=True)),
                ("instancia_origen", models.UUIDField()),
                ("sede_origen", models.CharField(choices=[("PLANTA-BAJA", "Planta baja"), ("PISO-4", "Piso 4"), ("PISO-3", "Piso 3")], max_length=20)),
                ("operacion", models.CharField(choices=[("CONSULTAR", "Consultar trámites"), ("CREAR", "Crear trámite"), ("SEGUIMIENTO", "Actualizar seguimiento")], max_length=20)),
                ("recibido_en", models.DateTimeField(auto_now_add=True)),
                ("resultado", models.JSONField(default=dict)),
                ("importado_por", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="paquetes_licencias", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "paquete de Licencias recibido",
                "verbose_name_plural": "paquetes de Licencias recibidos",
                "ordering": ["-recibido_en"],
            },
        ),
    ]
