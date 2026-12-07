"""Verificación en dos pasos (TOTP), límite de intentos, validación de archivos, retención de accesos y CI enmascarada."""

import base64
from datetime import timedelta
from io import StringIO

from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from . import roles, seguridad
from .archivos import CARGAS, validar_contenido, validar_documento
from .models import Acceso, Persona, Usuario
from .tests import BaseRolesTests

CLAVE = "clave-de-prueba-123"
# Vector de prueba del RFC 6238: secreto ASCII "12345678901234567890", instante 59 s -> 94287082 (8 dígitos).
SECRETO_RFC = base64.b32encode(b"12345678901234567890").decode().rstrip("=")


class TotpTests(BaseRolesTests):
    def test_vector_del_rfc_6238(self):
        self.assertEqual(seguridad._codigo(SECRETO_RFC, 59 // 30), "287082")
        self.assertEqual(seguridad.verificar_codigo(SECRETO_RFC, "287082", 0, ahora=59), 1)

    def test_un_codigo_sirve_una_sola_vez_y_tolera_un_paso_de_desfase(self):
        self.assertIsNone(seguridad.verificar_codigo(SECRETO_RFC, "287082", ultimo_paso=1, ahora=59))
        self.assertIsNotNone(seguridad.verificar_codigo(SECRETO_RFC, "287082", 0, ahora=59 + 30))
        self.assertIsNone(seguridad.verificar_codigo(SECRETO_RFC, "287082", 0, ahora=59 + 120))
        self.assertIsNone(seguridad.verificar_codigo(SECRETO_RFC, "abc123", 0, ahora=59))
        self.assertIsNone(seguridad.verificar_codigo("", "287082", 0, ahora=59))

    def test_activar_y_entrar_con_codigo(self):
        u = self.crear("adm", roles.ADMINISTRADOR)
        self.client.force_login(u)
        self.assertContains(self.client.get("/verificacion/"), "Activar")
        secreto = self.client.session["totp_pendiente"]
        malo = self.client.post("/verificacion/", {"codigo": "000000"})
        self.assertIn("Código incorrecto", [str(m) for m in get_messages(malo.wsgi_request)][0])
        codigo = seguridad._codigo(secreto, int(timezone.now().timestamp() // 30))
        self.client.post("/verificacion/", {"codigo": codigo})
        u.refresh_from_db()
        self.assertTrue(u.totp_activo and u.totp_secreto == secreto)
        self.assertTrue(Acceso.objects.filter(evento=Acceso.DOS_PASOS_ACTIVADO, usuario=u).exists())
        self.client.logout()

        # Sin código no entra; con un código vigente (y no usado antes) sí.
        self.client.post("/ingresar/", {"username": "adm", "password": CLAVE})
        self.assertNotIn("_auth_user_id", self.client.session)
        Usuario.objects.filter(pk=u.pk).update(totp_ultimo_paso=0)
        nuevo = seguridad._codigo(secreto, int(timezone.now().timestamp() // 30))
        self.client.post("/ingresar/", {"username": "adm", "password": CLAVE, "codigo": nuevo})
        self.assertEqual(int(self.client.session["_auth_user_id"]), u.pk)

    def test_el_secreto_no_va_al_historial(self):
        u = self.crear("adm", roles.ADMINISTRADOR)
        Usuario.objects.filter(pk=u.pk).update(totp_secreto="ABC", totp_activo=True)
        u.refresh_from_db()
        u.first_name = "Cambio"
        u.save()
        campos = {f.name for f in u.history.model._meta.get_fields()}
        self.assertFalse({"totp_secreto", "totp_activo", "totp_ultimo_paso"} & campos)

    @override_settings(EXIGIR_2FA=True)
    def test_quien_administra_debe_activarla_si_se_exige(self):
        adm = self.crear("adm", roles.ADMINISTRADOR)
        tec = self.crear("tec", roles.TECNICO, unidades=[self.riego])
        self.client.force_login(adm)
        self.assertRedirects(self.client.get("/visor/"), "/verificacion/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/verificacion/").status_code, 200)
        self.client.force_login(tec)
        self.assertEqual(self.client.get("/visor/").status_code, 200, "solo se exige a quienes administran")

    def test_el_login_del_admin_de_django_pasa_por_el_ingreso_propio(self):
        r = self.client.get("/admin/login/?next=/admin/")
        self.assertRedirects(r, "/ingresar/?next=/admin/", fetch_redirect_response=False)


class LimiteDeIntentosTests(BaseRolesTests):
    def test_bloquea_tras_demasiados_fallos_incluso_con_la_clave_correcta(self):
        self.crear("tec", roles.TECNICO, unidades=[self.riego])
        for _ in range(5):
            self.client.post("/ingresar/", {"username": "tec", "password": "mala"})
        r = self.client.post("/ingresar/", {"username": "tec", "password": CLAVE})
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, "Demasiados intentos", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_los_fallos_viejos_no_cuentan(self):
        tec = self.crear("tec", roles.TECNICO, unidades=[self.riego])
        for _ in range(5):
            self.client.post("/ingresar/", {"username": "tec", "password": "mala"})
        Acceso.objects.update(fecha=timezone.now() - timedelta(minutes=30))
        self.client.post("/ingresar/", {"username": "tec", "password": CLAVE})
        self.assertEqual(int(self.client.session["_auth_user_id"]), tec.pk)


class ArchivosTests(BaseRolesTests):
    def test_documentos(self):
        validar_documento(SimpleUploadedFile("acta.pdf", b"%PDF-1.4 contenido"))
        validar_documento(SimpleUploadedFile("tabla.xlsx", b"PK\x03\x04resto"))
        for nombre, datos in (("virus.exe", b"MZ..."), ("falso.pdf", b"MZ\x90\x00 no soy pdf"), ("raro.txt", b"a\x00b")):
            with self.assertRaises(ValidationError):
                validar_documento(SimpleUploadedFile(nombre, datos))

    def test_cargas_del_importador(self):
        validar_contenido(SimpleUploadedFile("lugares.geojson", b'{"type": "FeatureCollection"}'), CARGAS)
        with self.assertRaises(ValidationError):
            validar_contenido(SimpleUploadedFile("datos.xlsx", b"no es un zip"), CARGAS)
        with self.assertRaises(ValidationError):
            validar_contenido(SimpleUploadedFile("macro.exe", b"MZ"), CARGAS)


class PrivacidadTests(BaseRolesTests):
    def test_la_ci_no_sale_completa_en_listas(self):
        p = Persona.objects.create(nombre="Ana Rojas", ci="1234567")
        self.assertEqual(str(p), "Ana Rojas (CI ***567)")
        self.assertEqual(str(Persona.objects.create(nombre="Sin CI")), "Sin CI")

    def test_purgar_accesos_respeta_el_plazo(self):
        u = self.crear("tec", roles.TECNICO)
        viejo = Acceso.objects.create(evento=Acceso.INGRESO, usuario=u, nombre_usuario="tec")
        nuevo = Acceso.objects.create(evento=Acceso.INGRESO, usuario=u, nombre_usuario="tec")
        Acceso.objects.filter(pk=viejo.pk).update(fecha=timezone.now() - timedelta(days=400))
        call_command("purgar_accesos", "--simular", stdout=StringIO())
        self.assertEqual(Acceso.objects.count(), 2)
        call_command("purgar_accesos", stdout=StringIO())
        self.assertEqual(list(Acceso.objects.values_list("pk", flat=True)), [nuevo.pk])

    def test_cabeceras_de_seguridad(self):
        r = self.client.get("/ingresar/")
        self.assertIn("geolocation=(self)", r["Permissions-Policy"])
        self.assertIn("Content-Security-Policy-Report-Only", r)
        self.assertEqual(r["X-Frame-Options"], "DENY")
