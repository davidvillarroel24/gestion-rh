"""Pruebas de los endpoints iniciales de intercambio (sin escrituras)."""

from uuid import uuid4

from django.test import TestCase, override_settings

from core import roles

from .models import PerfilIntercambioLicencias, Tramite
from .paquetes import crear_paquete


@override_settings(LICENCIAS_INSTANCIA_ID="", LICENCIAS_SEDE="")
class IdentidadIntercambioTests(TestCase):
    def test_identidad_indica_configuracion_pendiente(self):
        r = self.client.get("/licencias/api/intercambio/identidad/")
        self.assertEqual(r.status_code, 503)


@override_settings(LICENCIAS_INSTANCIA_ID="11111111-1111-4111-8111-111111111111", LICENCIAS_SEDE="PISO-4")
class APIIntercambioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from core.roles import sincronizar_roles
        sincronizar_roles()

    def usuario(self, nombre, rol=None):
        from core.models import Usuario
        from django.contrib.auth.models import Group

        usuario = Usuario.objects.create_user(nombre, password="clave-de-prueba-123")
        if rol:
            usuario.groups.add(Group.objects.get(name=rol))
        return usuario

    def perfil(self, usuario, operacion="CREAR", lectura=None, escritura=None, sede="PISO-4"):
        return PerfilIntercambioLicencias.objects.create(
            rol=usuario.groups.get(), sede=sede, operacion=operacion,
            columnas_lectura=lectura or [], columnas_escritura=escritura or [],
        )

    def test_identidad_configurada_es_publica(self):
        r = self.client.get("/licencias/api/intercambio/identidad/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["instalacion"], {
            "instancia_id": "11111111-1111-4111-8111-111111111111", "sede": "PISO-4"})

    def test_perfil_exige_sesion_y_acceso_a_licencias(self):
        url = "/licencias/api/intercambio/perfil/?operacion=CREAR"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.usuario("sin-rol", roles.ADMINISTRADOR))
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_perfil_devuelve_solo_permisos_activos_del_usuario(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, lectura=["numero", "aop"], escritura=["numero"])
        self.client.force_login(usuario)
        r = self.client.get("/licencias/api/intercambio/perfil/?operacion=CREAR")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["columnas_lectura"], ["aop", "numero"])
        self.assertEqual(r.json()["columnas_escritura"], ["numero"])
        self.assertTrue(r.json()["autorizado"])

    def test_validar_paquete_autenticado_sin_perfil_no_autoriza_campos(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.client.force_login(usuario)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino="11111111-1111-4111-8111-111111111111", sede_destino="PISO-4",
            operacion="CREAR", columnas_lectura={"numero"},
            registros=[{"referencia_origen": {"instancia_id": origen, "entidad": "tramite", "id_local": 4},
                        "campos": {"numero": "A-4"}}],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Tramite.objects.exists(), "validar no debe crear ni modificar trámites")

    def test_validar_paquete_con_perfil_no_escribe_en_base(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, lectura=["numero"], escritura=["numero"])
        self.client.force_login(usuario)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino="11111111-1111-4111-8111-111111111111", sede_destino="PISO-4",
            operacion="CREAR", columnas_lectura={"numero"},
            registros=[{"referencia_origen": {"instancia_id": origen, "entidad": "tramite", "id_local": 4},
                        "campos": {"numero": "A-4"}}],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["valido"])
        self.assertFalse(r.json()["escritura_habilitada"])
        self.assertFalse(Tramite.objects.exists())

    def test_validar_rechaza_json_invalido_y_destinatario_incorrecto(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.client.force_login(usuario)
        self.assertEqual(self.client.post("/licencias/api/intercambio/validar/", "{", content_type="application/json").status_code, 400)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino=str(uuid4()), sede_destino="PISO-4", operacion="CREAR",
            columnas_lectura=[], registros=[],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("otra instalación", r.json()["error"])
