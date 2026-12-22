"""Pruebas puras del contrato de eventos bidireccionales."""

from copy import deepcopy
from uuid import uuid4

from django.test import SimpleTestCase

from .paquetes import PaqueteInvalido, crear_paquete, validar_paquete


class PaquetesTests(SimpleTestCase):
    def setUp(self):
        self.origen = str(uuid4())
        self.destino = str(uuid4())
        self.registro = str(uuid4())
        self.evento = {
            "registro_id": self.registro,
            "tipo": "CREADO",
            "antes": None,
            "despues": {"numero": "A-41", "observaciones": "Nuevo trámite", "id": 999},
        }
        self.base = {
            "instancia_origen": self.origen,
            "sede_origen": "PLANTA-BAJA",
            "instancia_destino": self.destino,
            "sede_destino": "PISO-4",
            "permisos_por_accion": {"CREADO": {"numero", "observaciones"}},
            "eventos": [self.evento],
        }

    def validar(self, paquete, permisos=None, destino=None, sede="PISO-4"):
        return validar_paquete(
            paquete,
            instancia_destino=destino or self.destino,
            sede_destino=sede,
            permisos_por_accion=permisos if permisos is not None else {
                "CREADO": {"numero", "observaciones"}, "EDITADO": {"numero", "observaciones"}},
        )

    def test_crear_filtra_por_accion_y_validar_paquete(self):
        paquete = crear_paquete(**self.base)
        evento, = paquete["eventos"]
        self.assertEqual(evento["registro_id"], self.registro)
        self.assertEqual(evento["tipo"], "CREADO")
        self.assertIsNone(evento["antes"])
        self.assertEqual(evento["despues"], {"numero": "A-41", "observaciones": "Nuevo trámite"})
        self.assertEqual(self.validar(paquete)["paquete_id"], paquete["paquete_id"])

    def test_edicion_transporta_antes_y_despues(self):
        anterior = {"numero": "A-41", "observaciones": "Antes"}
        evento = {"registro_id": self.registro, "tipo": "EDITADO", "antes": anterior,
                  "despues": {"numero": "A-41", "observaciones": "Después"}}
        datos = {**self.base, "permisos_por_accion": {"EDITADO": {"numero", "observaciones"}},
                 "eventos": [evento]}
        paquete = crear_paquete(**datos)
        self.assertEqual(paquete["eventos"][0]["antes"], anterior)
        self.assertEqual(paquete["eventos"][0]["despues"]["observaciones"], "Después")
        self.assertEqual(self.validar(paquete)["eventos"][0]["tipo"], "EDITADO")

    def test_eventos_de_un_registro_pueden_ir_juntos_en_cualquier_direccion(self):
        registro = str(uuid4())
        alta = {"registro_id": registro, "tipo": "CREADO", "antes": None, "despues": {"numero": "1"}}
        edicion = {"registro_id": registro, "tipo": "EDITADO", "antes": {"numero": "1"},
                   "despues": {"numero": "2"}}
        datos = {**self.base, "sede_origen": "PISO-4", "sede_destino": "PLANTA-BAJA",
                 "permisos_por_accion": {"CREADO": {"numero"}, "EDITADO": {"numero"}},
                 "eventos": [edicion, alta]}
        paquete = crear_paquete(**datos)
        validado = self.validar(paquete, {"CREADO": {"numero"}, "EDITADO": {"numero"}},
                                self.destino, "PLANTA-BAJA")
        self.assertEqual([e["tipo"] for e in validado["eventos"]], ["EDITADO", "CREADO"])

    def test_misma_fecha_no_identifica_ni_rechaza_eventos_distintos(self):
        momento = "2026-12-22T12:00:00.123+00:00"
        eventos = [
            {"registro_id": str(uuid4()), "tipo": "CREADO", "ocurrido_en": momento,
             "antes": None, "despues": {"numero": "1"}},
            {"registro_id": str(uuid4()), "tipo": "CREADO", "ocurrido_en": momento,
             "antes": None, "despues": {"numero": "2"}},
        ]
        datos = {**self.base, "permisos_por_accion": {"CREADO": {"numero"}}, "eventos": eventos}
        paquete = crear_paquete(**datos)
        self.assertNotEqual(paquete["eventos"][0]["evento_id"], paquete["eventos"][1]["evento_id"])
        fechas = [e["ocurrido_en"] for e in paquete["eventos"]]
        self.assertEqual(fechas[0], fechas[1])
        self.assertIn(".123", fechas[0])

    def test_crear_rechaza_evento_duplicado(self):
        datos = deepcopy(self.base)
        datos["eventos"][0]["evento_id"] = str(uuid4())
        datos["eventos"].append(deepcopy(datos["eventos"][0]))
        with self.assertRaisesRegex(PaqueteInvalido, "evento_id está repetido"):
            crear_paquete(**datos)

    def test_rechaza_origen_igual_destino(self):
        datos = {**self.base, "instancia_destino": self.origen}
        with self.assertRaisesRegex(PaqueteInvalido, "instalaciones distintas"):
            crear_paquete(**datos)

    def test_rechaza_instalacion_o_sede_destino_equivocada(self):
        paquete = crear_paquete(**self.base)
        with self.assertRaisesRegex(PaqueteInvalido, "otra instalación"):
            self.validar(paquete, destino=str(uuid4()))
        with self.assertRaisesRegex(PaqueteInvalido, "otra sede"):
            self.validar(paquete, sede="PLANTA-BAJA")

    def test_rechaza_columnas_fuera_de_perfil_receptor(self):
        paquete = crear_paquete(**self.base)
        with self.assertRaisesRegex(PaqueteInvalido, "no autorizadas"):
            self.validar(paquete, {"CREADO": {"numero"}})

    def test_rechaza_evento_editado_sin_estado_anterior_comparable(self):
        datos = {**self.base, "permisos_por_accion": {"EDITADO": {"numero"}},
                 "eventos": [{"registro_id": self.registro, "tipo": "EDITADO", "antes": {"numero": "1"},
                              "despues": {"observaciones": "2"}}]}
        with self.assertRaisesRegex(PaqueteInvalido, "mismas columnas"):
            crear_paquete(**datos)

    def test_rechaza_id_local_como_campo_escribible(self):
        datos = {**self.base, "permisos_por_accion": {"CREADO": {"id"}}}
        with self.assertRaisesRegex(PaqueteInvalido, "solo lectura o calculadas"):
            crear_paquete(**datos)

    def test_rechaza_version_de_contrato_anterior(self):
        paquete = crear_paquete(**self.base)
        paquete["version"] = 1
        with self.assertRaisesRegex(PaqueteInvalido, "versión"):
            self.validar(paquete)

