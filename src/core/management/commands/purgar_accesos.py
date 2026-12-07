"""
Borra los registros de acceso (IP, navegador, sesión) más viejos que el plazo de conservación.

Los registros de acceso son datos personales y a la vez evidencia de auditoría: no se guardan para siempre ni se
borran por rutina sin plazo. El plazo (por defecto 12 meses, DJANGO_ACCESOS_MESES) debe estar aprobado por la
Gobernación en su PISI / tabla de conservación. Programarlo, por ejemplo, una vez por semana:

    docker compose exec web python manage.py purgar_accesos
"""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Acceso


class Command(BaseCommand):
    help = "Borra los registros de acceso más viejos que el plazo de conservación."

    def add_arguments(self, parser):
        parser.add_argument("--meses", type=int, default=settings.ACCESOS_CONSERVAR_MESES,
                            help="Meses a conservar (por defecto: DJANGO_ACCESOS_MESES, 12).")
        parser.add_argument("--simular", action="store_true", help="Solo cuenta, no borra.")

    def handle(self, *args, meses, simular, **opciones):
        if meses < 1:
            self.stderr.write("El plazo mínimo es de 1 mes.")
            return
        limite = timezone.now() - timedelta(days=30 * meses)
        viejos = Acceso.objects.filter(fecha__lt=limite)
        cantidad = viejos.count()
        if simular:
            self.stdout.write(f"Se borrarían {cantidad} registros anteriores a {limite:%Y-%m-%d}.")
            return
        viejos.delete()
        self.stdout.write(f"Se borraron {cantidad} registros de acceso anteriores a {limite:%Y-%m-%d}.")
