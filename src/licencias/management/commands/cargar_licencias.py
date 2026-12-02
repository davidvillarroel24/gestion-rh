"""
Carga una planilla grande de licencias (p. ej. «RECEPCIÓN UCyFA.xlsx» con todo el historial) con la misma
conversión que «Importar» en /licencias/importar/, pero sin el límite de tiempo de una página web.

Cada hoja queda como una carga en la lista de Importar: se puede revertir desde ahí.

    python manage.py cargar_licencias "RECEPCIÓN UCyFA.xlsx" --seco      # solo revisar
    python manage.py cargar_licencias "RECEPCIÓN UCyFA.xlsx"             # cargar IRAP y Consulta_Categoria
"""

import os
import time

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from core.models import Usuario
from importador.models import Importacion
from licencias import carga
from licencias.importacion import _procesar

HOJAS = {"IRAP": "tramites", "Consulta_Categoria": "consultas"}


class Command(BaseCommand):
    help = "Carga trámites de licencias desde un Excel (hojas IRAP y Consulta_Categoria por defecto)."

    def add_arguments(self, parser):
        parser.add_argument("archivo")
        parser.add_argument("--hoja", action="append", metavar="HOJA=destino",
                            help="Hoja y destino (tramites o consultas). Por defecto IRAP=tramites y "
                                 "Consulta_Categoria=consultas.")
        parser.add_argument("--usuario", help="Quién figura como autor de la carga (por defecto, el primer superusuario).")
        parser.add_argument("--seco", action="store_true", help="Solo revisar: no guarda nada.")
        parser.add_argument("--con-duplicados", action="store_true",
                            help="No omitir filas que ya existen (misma AOP, fecha y tipo de documento).")

    def handle(self, archivo, hoja=None, usuario=None, seco=False, con_duplicados=False, **opciones):
        if not os.path.isfile(archivo):
            raise CommandError(f"No existe {archivo}")
        hojas = dict(h.split("=", 1) for h in hoja) if hoja else HOJAS
        if any(d not in ("tramites", "consultas") for d in hojas.values()):
            raise CommandError("El destino de cada hoja es «tramites» o «consultas».")
        autor = (Usuario.objects.filter(username=usuario).first() if usuario
                 else Usuario.objects.filter(is_superuser=True).order_by("id").first())
        if autor is None:
            raise CommandError("No hay un usuario para firmar la carga (use --usuario).")

        for nombre_hoja, destino in hojas.items():
            inicio = time.monotonic()
            imp = Importacion(tipo=Importacion.TABULAR, destino="licencias:planilla", usuario=autor,
                              nombre_archivo=f"{os.path.basename(archivo)} · {nombre_hoja}"[:255],
                              opciones={"origen": "planilla", "hoja": nombre_hoja, "destino": destino,
                                        "omitir_duplicados": not con_duplicados})
            with open(archivo, "rb") as f:
                imp.archivo.save(os.path.basename(archivo), File(f), save=False)
            imp.save()
            try:
                contexto, validas = _procesar(imp)
                if contexto["hoja"] != nombre_hoja:
                    raise CommandError(f"El archivo no tiene la hoja «{nombre_hoja}» (tiene {', '.join(contexto['hojas'])}).")
                self.stdout.write(f"{nombre_hoja} -> {destino}: {contexto['validas']} válidas "
                                  f"({contexto['con_avisos']} con avisos), {contexto['duplicadas']} ya existían, "
                                  f"{contexto['n_errores']} con errores.")
                for n, texto in contexto["errores"][:15]:
                    self.stdout.write(f"   fila {n}: {texto}")
                if seco or not validas:
                    raise _Descartar
                creados = carga.guardar(validas, destino, autor, imp)
                self.stdout.write(self.style.SUCCESS(
                    f"   cargados {len(creados)} trámites en {time.monotonic() - inicio:.0f} s (carga #{imp.pk}, reversible)."))
            except (_Descartar, CommandError, Exception) as e:
                imp.archivo.delete(save=False)
                imp.delete()
                if not isinstance(e, _Descartar):
                    raise


class _Descartar(Exception):
    pass
