"""Pruebas del contrato versionado de intercambio de Licencias."""

from copy import deepcopy
from uuid import uuid4

from django.test import SimpleTestCase

from .paquetes import PaqueteInvalido, crear_paquete, validar_paquete


class PaquetesTests(SimpleTestCase):
    def setUp(self):
        self.origen = str(uuid4())
        self.destino = str(uuid4())
        self.base = {
            "instancia_origen": self.origen,
            "sede_origen": "PLANTA-BAJA",
            "instancia_destino": self.destino,
            "sede_destino": "PISO-4",
            "operacion": "CREAR",
            "columnas_lectura": {"numero", "observaciones"},
            "registros": [{
                "referencia_origen": {"instancia_id": self.origen, "entidad": "tramite", "id_local": 41},
                "campos": {"numero": "A-41", "observaciones": "Nuevo trámite", "id": 999},
            }],
        }

    def test_crear_filtra_campos_y_validar_acepta_el_paquete(self):
        paquete = crear_paquete(**self.base)
        self.assertEqual(paquete["registros"][0]["campos"],
                         {"numero": "A-41", "observaciones": "Nuevo trámite"})
        validado = validar_paquete(paquete, instancia_destino=self.destino, sede_destino="PISO-4",
                                   columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})
        self.assertEqual(validado["paquete_id"], paquete["paquete_id"])

    def test_crear_rechaza_referencia_duplicada_que_no_podria_validarse(self):
        datos = deepcopy(self.base)
        datos["registros"].append(deepcopy(datos["registros"][0]))
        with self.assertRaisesRegex(PaqueteInvalido, "se repite"):
            crear_paquete(**datos)

    def test_crear_rechaza_instalacion_de_origen_igual_a_destino(self):
        datos = {**self.base, "instancia_destino": self.origen}
        with self.assertRaisesRegex(PaqueteInvalido, "instalaciones distintas"):
            crear_paquete(**datos)

    def test_validar_rechaza_paquete_dirigido_a_la_misma_instalacion(self):
        paquete = crear_paquete(**self.base)
        paquete["destino"]["instancia_id"] = self.origen
        with self.assertRaisesRegex(PaqueteInvalido, "instalaciones distintas"):
            validar_paquete(paquete, instancia_destino=self.origen, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})

    def test_validar_rechaza_campo_no_autorizado_por_el_receptor(self):
        paquete = crear_paquete(**self.base)
        paquete["registros"][0]["campos"]["observaciones"] = "No autorizado"
        with self.assertRaisesRegex(PaqueteInvalido, "no autorizadas"):
            validar_paquete(paquete, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero"})

    def test_validar_rechaza_paquete_para_otra_instalacion_o_sede(self):
        paquete = crear_paquete(**self.base)
        with self.assertRaisesRegex(PaqueteInvalido, "otra instalación"):
            validar_paquete(paquete, instancia_destino=str(uuid4()), sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})
        with self.assertRaisesRegex(PaqueteInvalido, "otra sede"):
            validar_paquete(paquete, instancia_destino=self.destino, sede_destino="PLANTA-BAJA",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})

    def test_validar_rechaza_formato_version_y_esquema_incompatibles(self):
        paquete = crear_paquete(**self.base)
        for campo, valor in (("formato", "otro.formato"), ("version", 99)):
            alterado = deepcopy(paquete)
            alterado[campo] = valor
            with self.subTest(campo=campo), self.assertRaisesRegex(PaqueteInvalido, "versión"):
                validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                                columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})
        alterado = deepcopy(paquete)
        alterado["columnas_esquema"].reverse()
        with self.assertRaisesRegex(PaqueteInvalido, "esquema"):
            validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})

    def test_validar_rechaza_metadatos_de_campos_inconsistentes(self):
        paquete = crear_paquete(**self.base)
        alterado = deepcopy(paquete)
        alterado["columnas_autorizadas"] = ["numero"]
        with self.assertRaisesRegex(PaqueteInvalido, "no coincide"):
            validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})
        alterado = deepcopy(paquete)
        alterado["columnas_autorizadas"] = ["numero", "numero"]
        with self.assertRaisesRegex(PaqueteInvalido, "no es válida"):
            validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})

    def test_validar_rechaza_referencias_repetidas_o_de_instalacion_ajena(self):
        paquete = crear_paquete(**self.base)
        alterado = deepcopy(paquete)
        alterado["registros"].append(deepcopy(alterado["registros"][0]))
        with self.assertRaisesRegex(PaqueteInvalido, "se repite"):
            validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})
        alterado = deepcopy(paquete)
        alterado["registros"][0]["referencia_origen"]["instancia_id"] = str(uuid4())
        with self.assertRaisesRegex(PaqueteInvalido, "no corresponde"):
            validar_paquete(alterado, instancia_destino=self.destino, sede_destino="PISO-4",
                            columnas_lectura=set(), columnas_escritura={"numero", "observaciones"})

