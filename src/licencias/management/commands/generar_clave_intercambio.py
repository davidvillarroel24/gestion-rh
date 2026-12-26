"""Genera una clave RSA de instalación fuera del repositorio."""

import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Genera la clave privada RSA de intercambio de Licencias para esta instalación."

    def handle(self, *args, **options):
        configurada = str(getattr(settings, "LICENCIAS_CLAVE_PRIVADA", "") or "").strip()
        if not configurada:
            raise CommandError("Configura LICENCIAS_CLAVE_PRIVADA en deploy/.env antes de generar la clave.")
        ruta = Path(configurada).resolve()
        repositorio = settings.BASE_DIR.parent.resolve()
        try:
            ruta.relative_to(repositorio)
        except ValueError:
            pass
        else:
            raise CommandError("La clave privada debe guardarse fuera del repositorio.")
        if ruta.exists():
            raise CommandError(f"Ya existe {ruta}; no se sobrescribió la clave.")
        if not ruta.parent.is_dir():
            raise CommandError(f"Crea primero la carpeta protegida: {ruta.parent}")

        clave = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        contenido = clave.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        descriptor = None
        try:
            descriptor = os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as archivo:
                descriptor = None
                archivo.write(contenido)
        except OSError as error:
            if descriptor is not None:
                os.close(descriptor)
            raise CommandError(f"No se pudo crear la clave privada: {error}") from error

        self.stdout.write(self.style.SUCCESS(f"Clave creada: {ruta}"))
        self.stdout.write("La clave pública se publicará en la identidad de esta instalación.")
        self.stdout.write("En Windows, limita por ACL la lectura del archivo a la cuenta del servicio Django y administradores.")
