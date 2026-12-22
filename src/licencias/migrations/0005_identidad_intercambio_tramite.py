import uuid

from django.db import migrations, models


def asignar_identidades(apps, schema_editor):
    Tramite = apps.get_model("licencias", "Tramite")
    Historico = apps.get_model("licencias", "HistoricalTramite")
    base = schema_editor.connection.alias
    identidades = {}
    for tramite in Tramite.objects.using(base).only("pk").iterator(chunk_size=1000):
        identidad = uuid.uuid4()
        Tramite.objects.using(base).filter(pk=tramite.pk).update(intercambio_id=identidad)
        identidades[tramite.pk] = identidad

    lote = []
    for historico in Historico.objects.using(base).only("history_id", "id").iterator(chunk_size=1000):
        historico.intercambio_id = identidades.get(historico.id, uuid.uuid4())
        lote.append(historico)
        if len(lote) == 500:
            Historico.objects.using(base).bulk_update(lote, ["intercambio_id"], batch_size=500)
            lote.clear()
    if lote:
        Historico.objects.using(base).bulk_update(lote, ["intercambio_id"], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("licencias", "0004_perfil_intercambio_licencias"),
    ]

    operations = [
        migrations.AddField(
            model_name="tramite",
            name="intercambio_id",
            field=models.UUIDField(editable=False, help_text="Identificador global estable; se conserva al intercambiar entre sedes.", null=True),
        ),
        migrations.AddField(
            model_name="historicaltramite",
            name="intercambio_id",
            field=models.UUIDField(editable=False, help_text="Identificador global estable; se conserva al intercambiar entre sedes.", null=True),
        ),
        migrations.RunPython(asignar_identidades, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="tramite",
            name="intercambio_id",
            field=models.UUIDField(default=uuid.uuid4, editable=False, help_text="Identificador global estable; se conserva al intercambiar entre sedes.", unique=True),
        ),
        migrations.AlterField(
            model_name="historicaltramite",
            name="intercambio_id",
            field=models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, help_text="Identificador global estable; se conserva al intercambiar entre sedes."),
        ),
    ]
