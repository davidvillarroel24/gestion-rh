"""Pruebas de los endpoints iniciales de intercambio (sin escrituras)."""

from uuid import uuid4

from django.test import TestCase, override_settings

from core import roles

from .models import (AOP, ConfiguracionLicencias, EventoIntercambioLicencias, EventoIntercambioRecibido,
                     PerfilIntercambioLicencias, Tramite)
from .paquetes import crear_paquete


@override_settings(LICENCIAS_INSTANCIA_ID="", LICENCIAS_SEDE="")
class IdentidadIntercambioTests(TestCase):
    def test_identidad_indica_configuracion_pendiente(self):
        r = self.client.get("/licencias/api/intercambio/identidad/")
        self.assertEqual(r.status_code, 503)


@override_settings(
    LICENCIAS_INSTANCIA_ID="11111111-1111-4111-8111-111111111111",
    LICENCIAS_SEDE="PISO-4",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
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

    def test_manifest_se_sirve_con_mime_pwa(self):
        r = self.client.get("/licencias/manifest.webmanifest")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r["Content-Type"].startswith("application/manifest+json"))

    def test_pagina_movil_y_service_worker_exigen_rol_de_licencias(self):
        self.client.force_login(self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS))
        pagina = self.client.get("/licencias/movil/")
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, 'rel="manifest"')
        self.assertContains(pagina, "movil.js")
        worker = self.client.get("/licencias/sw.js")
        self.assertEqual(worker.status_code, 200)
        self.assertEqual(worker["Service-Worker-Allowed"], "/licencias/")
        self.assertContains(worker, "licencias-shell-v1")

    def test_perfil_exige_sesion_y_acceso_a_licencias(self):
        url = "/licencias/api/intercambio/perfil/?operacion=CREAR"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_login(self.usuario("sin-rol", roles.ADMINISTRADOR))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.usuario("sin-perfil", roles.FUNCIONARIO_LICENCIAS))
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

    def test_funcionario_queda_limitado_por_columnas_configuradas_en_licencias(self):
        usuario = self.usuario("funcionario-limite", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, operacion="CONSULTAR", lectura=["numero", "observaciones"], escritura=[])
        ConfiguracionLicencias.objects.create(columnas_funcionario=["numero"])
        self.client.force_login(usuario)
        r = self.client.get("/licencias/api/intercambio/perfil/?operacion=CONSULTAR")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["columnas_lectura"], ["numero"])

    def test_administrador_licencias_tiene_todos_los_campos_sin_perfil(self):
        usuario = self.usuario("admin-licencias", roles.ADMIN_LICENCIAS)
        ConfiguracionLicencias.objects.create(columnas_funcionario=["numero"])
        self.client.force_login(usuario)
        r = self.client.get("/licencias/api/intercambio/perfil/?operacion=EDITAR")
        self.assertEqual(r.status_code, 200)
        self.assertIn("observaciones", r.json()["columnas_lectura"])
        self.assertIn("observaciones", r.json()["columnas_escritura"])

    def test_validar_paquete_autenticado_sin_perfil_no_autoriza_campos(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.client.force_login(usuario)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino="11111111-1111-4111-8111-111111111111", sede_destino="PISO-4",
            permisos_por_accion={"CREADO": {"numero"}},
            eventos=[{"registro_id": str(uuid4()), "tipo": "CREADO", "antes": None,
                      "despues": {"numero": "A-4"}}],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Tramite.objects.exists(), "validar no debe crear ni modificar trámites")

    def test_validar_paquete_con_perfil_no_escribe_en_base(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, operacion="CREAR", lectura=["numero"], escritura=["numero"])
        self.client.force_login(usuario)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino="11111111-1111-4111-8111-111111111111", sede_destino="PISO-4",
            permisos_por_accion={"CREADO": {"numero"}},
            eventos=[{"registro_id": str(uuid4()), "tipo": "CREADO", "antes": None,
                      "despues": {"numero": "A-4"}}],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["valido"])
        self.assertFalse(r.json()["escritura_habilitada"])
        self.assertFalse(Tramite.objects.exists())

    def test_validar_rechaza_json_invalido_y_destinatario_incorrecto(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, operacion="CREAR", lectura=[], escritura=[])
        self.client.force_login(usuario)
        self.assertEqual(self.client.post("/licencias/api/intercambio/validar/", "{", content_type="application/json").status_code, 400)
        origen = str(uuid4())
        paquete = crear_paquete(
            instancia_origen=origen, sede_origen="PLANTA-BAJA",
            instancia_destino=str(uuid4()), sede_destino="PISO-4",
            permisos_por_accion={"CREADO": set()},
            eventos=[{"registro_id": str(uuid4()), "tipo": "CREADO", "antes": None, "despues": {}}],
        )
        r = self.client.post("/licencias/api/intercambio/validar/", paquete, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("otra instalación", r.json()["error"])

    def test_consulta_pagina_y_devuelve_solo_campos_autorizados(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, operacion="CONSULTAR", lectura=["numero"], escritura=[])
        tramite = Tramite.objects.create(aop=AOP.objects.create(nombre="AOP visible"), numero="T-1",
                                         observaciones="Campo reservado")
        self.client.force_login(usuario)
        r = self.client.get("/licencias/api/intercambio/tramites/?limite=1")
        self.assertEqual(r.status_code, 200)
        registro, = r.json()["registros"]
        self.assertEqual(registro["campos"], {"numero": "T-1"})
        self.assertEqual(registro["referencia_origen"]["entidad"], "tramite")
        self.assertEqual(registro["registro_id"], str(tramite.intercambio_id))
        self.assertIsNone(r.json()["siguiente_desde"])

    def test_identificador_de_intercambio_es_inmutable(self):
        tramite = Tramite.objects.create(aop=AOP.objects.create(nombre="Identidad estable"), numero="T-2")
        original = tramite.intercambio_id
        tramite.intercambio_id = uuid4()
        tramite.save()
        tramite.refresh_from_db()
        self.assertEqual(tramite.intercambio_id, original)

    def test_crear_y_editar_tramite_registra_eventos_con_antes_y_despues(self):
        aop = AOP.objects.create(nombre="AOP con eventos")
        tramite = Tramite.objects.create(aop=aop, numero="L-1")
        creado = EventoIntercambioLicencias.objects.get(tramite=tramite, tipo="CREADO")
        self.assertIsNone(creado.antes)
        self.assertEqual(creado.registro_id, tramite.intercambio_id)
        self.assertEqual(creado.despues["numero"], "L-1")
        self.assertEqual(creado.despues["aop"], "AOP con eventos")

        tramite.numero = "L-2"
        tramite.save()
        editado = EventoIntercambioLicencias.objects.get(tramite=tramite, tipo="EDITADO")
        self.assertEqual(editado.antes, {"numero": "L-1"})
        self.assertEqual(editado.despues, {"numero": "L-2"})
        self.assertEqual(editado.registro_id, creado.registro_id)

    def test_guardar_sin_cambios_no_crea_evento(self):
        tramite = Tramite.objects.create(aop=AOP.objects.create(nombre="Sin cambios"), numero="L-3")
        tramite.save()
        self.assertEqual(EventoIntercambioLicencias.objects.filter(tramite=tramite).count(), 1)

    def _permisos_aplicar(self, usuario):
        for operacion, campos in (("CREAR", ["aop", "numero"]), ("EDITAR", ["numero"])):
            self.perfil(usuario, operacion=operacion, lectura=campos, escritura=campos)

    def _paquete_evento(self, evento, origen=None, permisos=None):
        return crear_paquete(
            instancia_origen=origen or str(uuid4()), sede_origen="PLANTA-BAJA",
            instancia_destino="11111111-1111-4111-8111-111111111111", sede_destino="PISO-4",
            permisos_por_accion=permisos or {"CREADO": {"aop", "numero"}, "EDITADO": {"numero"}},
            eventos=[evento],
        )

    def test_aplicar_paquete_crea_tramite_y_repetirlo_no_duplica(self):
        usuario = self.usuario("recibe-creacion", roles.FUNCIONARIO_LICENCIAS)
        self._permisos_aplicar(usuario)
        self.client.force_login(usuario)
        registro_id = str(uuid4())
        paquete = self._paquete_evento({"registro_id": registro_id, "tipo": "CREADO", "antes": None,
                                        "despues": {"aop": "AOP recibida", "numero": "I-10"}})
        primera = self.client.post("/licencias/api/intercambio/aplicar/", paquete, content_type="application/json")
        segunda = self.client.post("/licencias/api/intercambio/aplicar/", paquete, content_type="application/json")
        self.assertEqual(primera.status_code, 200)
        self.assertEqual((primera.json()["aplicado"], primera.json()["conflicto"]), (1, 0))
        self.assertTrue(segunda.json()["repetido"])
        self.assertEqual(Tramite.objects.filter(intercambio_id=registro_id).count(), 1)
        self.assertEqual(EventoIntercambioRecibido.objects.count(), 1)
        self.assertFalse(EventoIntercambioLicencias.objects.filter(registro_id=registro_id).exists(),
                         "aplicar una escritura remota no debe generar un evento de salida")

    def test_edicion_llegada_antes_de_creacion_se_reintenta_sin_pisar_otro_cambio(self):
        usuario = self.usuario("recibe-orden", roles.FUNCIONARIO_LICENCIAS)
        self._permisos_aplicar(usuario)
        self.client.force_login(usuario)
        registro_id = str(uuid4())
        edicion = self._paquete_evento({"registro_id": registro_id, "tipo": "EDITADO", "antes": {"numero": "I-10"},
                                       "despues": {"numero": "I-11"}})
        r_edicion = self.client.post("/licencias/api/intercambio/aplicar/", edicion, content_type="application/json")
        self.assertEqual(r_edicion.json()["pendiente"], 1)
        creacion = self._paquete_evento({"registro_id": registro_id, "tipo": "CREADO", "antes": None,
                                        "despues": {"aop": "AOP en orden", "numero": "I-10"}})
        r_creacion = self.client.post("/licencias/api/intercambio/aplicar/", creacion, content_type="application/json")
        tramite = Tramite.objects.get(intercambio_id=registro_id)
        self.assertEqual(r_creacion.status_code, 200)
        self.assertEqual(tramite.numero, "I-11")
        self.assertEqual(EventoIntercambioRecibido.objects.get(contenido__tipo="EDITADO").estado, "APLICADO")

    def test_edicion_con_estado_anterior_distinto_se_conserva_como_conflicto(self):
        usuario = self.usuario("recibe-conflicto", roles.FUNCIONARIO_LICENCIAS)
        self._permisos_aplicar(usuario)
        self.client.force_login(usuario)
        tramite = Tramite.objects.create(aop=AOP.objects.create(nombre="AOP conflicto"), numero="LOCAL")
        paquete = self._paquete_evento({"registro_id": str(tramite.intercambio_id), "tipo": "EDITADO",
                                        "antes": {"numero": "REMOTO"}, "despues": {"numero": "NUEVO"}})
        r = self.client.post("/licencias/api/intercambio/aplicar/", paquete, content_type="application/json")
        tramite.refresh_from_db()
        self.assertEqual(r.json()["conflicto"], 1)
        self.assertEqual(tramite.numero, "LOCAL")
        self.assertEqual(EventoIntercambioRecibido.objects.get().estado, "CONFLICTO")

    def test_consulta_rechaza_busqueda_por_campo_no_autorizado(self):
        usuario = self.usuario("funcionario", roles.FUNCIONARIO_LICENCIAS)
        self.perfil(usuario, operacion="CONSULTAR", lectura=["fecha_presentacion"], escritura=[])
        self.client.force_login(usuario)
        r = self.client.get("/licencias/api/intercambio/tramites/?q=dato+privado")
        self.assertEqual(r.status_code, 403)
