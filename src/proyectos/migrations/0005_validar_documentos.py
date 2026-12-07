import core.archivos
import proyectos.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('proyectos', '0004_toneladas_tres_decimales'),
    ]

    operations = [
        migrations.AlterField(
            model_name='documento',
            name='archivo',
            field=models.FileField(upload_to=proyectos.models._ruta_documento, validators=[core.archivos.validar_documento]),
        ),
    ]
