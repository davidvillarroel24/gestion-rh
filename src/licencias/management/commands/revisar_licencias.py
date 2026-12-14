"""Resumen del revisor de datos (§11.6) en la consola: útil después de una carga grande.

    python manage.py revisar_licencias            # resumen y los 10 textos más frecuentes por campo
    python manage.py revisar_licencias --todos    # todos los textos

Solo muestra; las correcciones se hacen en /licencias/revision/ (quedan en el historial con el usuario).
"""

from django.core.management.base import BaseCommand

from licencias import revision


class Command(BaseCommand):
    help = "Muestra lo escrito en los trámites que no coincide con la configuración de licencias."

    def add_arguments(self, parser):
        parser.add_argument("--todos", action="store_true", help="Lista todos los textos (no solo los 10 más frecuentes).")

    def handle(self, *args, **opciones):
        limite = None if opciones["todos"] else 10
        datos = revision.resumen()
        for campo, titulo in revision.SECCIONES:
            if campo not in datos:
                continue
            d = datos[campo]
            self.stdout.write(self.style.MIGRATE_HEADING(f"\n{titulo}: {d['textos']} textos en {d['tramites']} trámites"))
            if d.get("ya_coinciden"):
                self.stdout.write(f"  {d['ya_coinciden']} trámites ya coinciden con la configuración (asignarlos en la página).")
            for g in d["grupos"][:limite]:
                sugerencia = f"  -> ¿{g.coincide or ' / '.join(map(str, g.sugerencias))}?" if (g.coincide or g.sugerencias) else ""
                self.stdout.write(f"  {g.cantidad:>7}  {g.muestra}{sugerencia}")
        c = revision.controles(limite=0)
        self.stdout.write(self.style.MIGRATE_HEADING("\nOtros controles"))
        self.stdout.write(f"  Categorías sin días: {len(c['sin_dias'])}")
        self.stdout.write(f"  Números de folder repetidos: {c['repetidos']['grupos']} ({c['repetidos']['tramites']} trámites)")
        self.stdout.write(f"  Fechas posteriores a hoy: {c['futuras']['total']}")
        self.stdout.write(f"  Mes de ingreso distinto al de la fecha: {c['mes_distinto']['total']}")
