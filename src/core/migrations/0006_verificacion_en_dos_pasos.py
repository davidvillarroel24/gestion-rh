from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_logos'),
    ]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='totp_secreto',
            field=models.CharField(blank=True, editable=False, max_length=64),
        ),
        migrations.AddField(
            model_name='usuario',
            name='totp_activo',
            field=models.BooleanField(default=False, editable=False, verbose_name='verificación en dos pasos'),
        ),
        migrations.AddField(
            model_name='usuario',
            name='totp_ultimo_paso',
            field=models.BigIntegerField(default=0, editable=False, help_text='Último código usado: no se acepta dos veces.'),
        ),
        migrations.AlterField(
            model_name='acceso',
            name='evento',
            field=models.CharField(choices=[('ingreso', 'Ingreso'), ('salida', 'Salida'), ('fallido', 'Intento fallido'), ('cambio_clave', 'Cambió su contraseña'), ('clave_restablecida', 'Contraseña restablecida'), ('sesion_cerrada', 'Sesión cerrada por un administrador'), ('dos_pasos_on', 'Activó la verificación en dos pasos'), ('dos_pasos_off', 'Desactivó la verificación en dos pasos')], max_length=20),
        ),
    ]
