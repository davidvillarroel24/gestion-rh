"""Intercambio entre sedes: lotes, datos de la AOP, cambios fuera del formulario y pendientes."""

from uuid import uuid4

from django.contrib.auth.models import Group
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.db import transaction
from django.test import TestCase, override_settings

from core import roles
from core.models import Persona, Usuario
from territorio.models import Municipio, Provincia, Region

from . import revision
from .models import AOP, Categoria, EventoIntercambioLicencias, EventoIntercambioRecibido, Tramite
from .paquetes import crear_paquete
from .recepcion import aplicar_paquete

ORIGEN = "22222222-2222-4222-8222-222222222222"
DESTINO = "11111111-1111-4111-8111-111111111111"


def alta(**campos):
    return {"evento_id": str(uuid4()), "registro_id": str(uuid4()), "tipo": "CREADO", "antes": None, "despues": campos}


def paquete(*eventos):
    return {"paquete_id": str(uuid4()), "origen": {"instancia_id": ORIGEN, "sede": "PLANTA-BAJA"},
            "eventos": list(eventos)}


@override_settings(
    LICENCIAS_INSTANCIA_ID=DESTINO, LICENCIAS_SEDE="PISO-4",
    STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
              "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class SedesTests(TestCase):
    def setUp(self):
        roles.sincronizar_roles()
        self.admin = Usuario.objects.create_user("jefe-sedes", password="clave-de-prueba-123")
        self.admin.groups.add(Group.objects.get(name=roles.ADMIN_LICENCIAS))
        cuadrado = MultiPolygon(Polygon(((0, 0), (0, 1), (1, 1), (1, 0), (0, 0))), srid=4326)
        region = Region.objects.create(nombre="Metropolitana")
        self.cercado = Municipio.objects.create(
            nombre="Cochabamba", codigo_ine="030101", region=region, geom=cuadrado,
            provincia=Provincia.objects.create(nombre="Cercado", codigo="0301"))

    def aop_completa(self, nombre="Granja Prueba"):
        aop = AOP.objects.create(nombre=nombre,
                                 representante=Persona.objects.create(nombre="Ana", correo="ana@ejemplo.bo"),
                                 consultor=Persona.objects.create(nombre="Luis", telefono="700"))
        aop.municipios.add(self.cercado)
        return aop

    def viajar(self, cambiar):
        """Hace `cambiar()` como si fuera en otra sede: devuelve sus eventos y deja la base como estaba."""
        ultimo = EventoIntercambioLicencias.objects.order_by("-id").values_list("id", flat=True).first() or 0
        punto = transaction.savepoint()
        cambiar()
        eventos = [{"evento_id": str(e.evento_id), "registro_id": str(e.registro_id), "tipo": e.tipo,
                    "antes": e.antes, "despues": e.despues}
                   for e in EventoIntercambioLicencias.objects.filter(id__gt=ultimo).order_by("id")]
        transaction.savepoint_rollback(punto)
        return eventos

    def editar_ficha(self, aop, **datos):
        self.client.force_login(self.admin)
        base = {"nombre": aop.nombre, "municipios": [self.cercado.pk], "representante": "Ana", "consultor": "Luis",
                "telefono": "700", "correo": "ana@ejemplo.bo"}
        r = self.client.post(f"/licencias/aop/{aop.pk}/", {**base, **datos})
        self.assertEqual(r.status_code, 302)

    def estados(self):
        return list(EventoIntercambioRecibido.objects.values_list("estado", "detalle"))

    def test_la_api_recibe_varios_eventos_del_mismo_tipo(self):
        altas = [{"registro_id": str(uuid4()), "tipo": "CREADO", "antes": None,
                  "despues": {"aop": f"AOP {n}", "numero": str(n)}} for n in (1, 2)]
        ediciones = [{"registro_id": a["registro_id"], "tipo": "EDITADO", "antes": {"numero": a["despues"]["numero"]},
                      "despues": {"numero": a["despues"]["numero"] + "-b"}} for a in altas]
        permisos = {"CREADO": {"aop", "numero"}, "EDITADO": {"numero"}}
        documento = crear_paquete(instancia_origen=ORIGEN, sede_origen="PLANTA-BAJA", instancia_destino=DESTINO,
                                  sede_destino="PISO-4", permisos_por_accion=permisos, eventos=altas + ediciones)
        self.client.force_login(self.admin)
        r = self.client.post("/licencias/api/intercambio/aplicar/", documento, content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["aplicado"], 4)
        self.assertEqual(sorted(Tramite.objects.values_list("numero", flat=True)), ["1-b", "2-b"])

    def test_un_alta_no_borra_ni_reemplaza_datos_de_la_aop(self):
        aop = self.aop_completa()
        aplicar_paquete(paquete(alta(aop="Granja Prueba", municipios=[], representante=None, consultor="Otra persona",
                                     telefono="999", correo="")), usuario=self.admin)
        aop.refresh_from_db()
        self.assertEqual((aop.representante.nombre, aop.consultor.nombre), ("Ana", "Luis"))
        self.assertEqual((aop.consultor.telefono, aop.representante.correo), ("700", "ana@ejemplo.bo"))
        self.assertEqual(list(aop.municipios.all()), [self.cercado])
        estado, detalle = self.estados()[0]
        self.assertEqual(estado, "APLICADO")
        self.assertIn("consultor", detalle)

    def test_un_alta_completa_lo_que_la_aop_no_tenia(self):
        aop = AOP.objects.create(nombre="Sin datos")
        aplicar_paquete(paquete(alta(aop="Sin datos", municipios=["Cochabamba"], representante="Ana",
                                     consultor=None, telefono="555", correo="ana@ejemplo.bo")), usuario=self.admin)
        aop.refresh_from_db()
        self.assertEqual((aop.representante.nombre, aop.representante.telefono), ("Ana", "555"))
        self.assertEqual(list(aop.municipios.all()), [self.cercado])

    def test_cambios_en_la_ficha_de_la_aop_viajan_sin_conflicto(self):
        aop = self.aop_completa()
        Tramite.objects.create(aop=aop, numero="1")
        Tramite.objects.create(aop=aop, numero="2")
        eventos = self.viajar(lambda: self.editar_ficha(aop, telefono="711"))
        self.assertEqual([e["despues"] for e in eventos], [{"telefono": "711"}] * 2)
        aplicar_paquete(paquete(*eventos), usuario=self.admin)
        self.assertEqual([e for e, _ in self.estados()], ["APLICADO"] * 2)
        self.assertEqual(Persona.objects.get(nombre="Luis").telefono, "711")

    def test_cambio_de_nombre_de_la_aop_conserva_sus_datos(self):
        aop = self.aop_completa()
        Tramite.objects.create(aop=aop, numero="1")
        Tramite.objects.create(aop=aop, numero="2")
        eventos = self.viajar(lambda: self.editar_ficha(aop, nombre="Granja Nueva"))
        aplicar_paquete(paquete(*eventos), usuario=self.admin)
        self.assertEqual([e for e, _ in self.estados()], ["APLICADO"] * 2)
        nueva = AOP.objects.get(nombre="Granja Nueva")
        self.assertEqual(nueva.tramites.count(), 2)
        self.assertEqual((nueva.representante.nombre, nueva.consultor.nombre), ("Ana", "Luis"))
        self.assertEqual(list(nueva.municipios.all()), [self.cercado])

    def test_la_revision_de_datos_genera_eventos(self):
        aop = AOP.objects.create(nombre="AOP revisada")
        tramite = Tramite.objects.create(aop=aop, tecnico="J PEREZ", texto_original={"municipios": "Cbba"})
        revision.unificar_texto("tecnico", "j perez", "Juan Perez", self.admin)
        revision.asignar_municipio("cbba", self.cercado, self.admin)
        editados = EventoIntercambioLicencias.objects.filter(tramite=tramite, tipo="EDITADO").order_by("id")
        self.assertEqual([e.despues for e in editados],
                         [{"tecnico": "Juan Perez"}, {"municipios": ["Cochabamba"]}])

    def test_un_pendiente_se_aplica_al_reimportar_cuando_ya_existe_el_catalogo(self):
        documento = paquete(alta(aop="Con categoría nueva", categoria="CAT X"))
        resumen, _ = aplicar_paquete(documento, usuario=self.admin)
        self.assertEqual(resumen["pendiente"], 1)
        Categoria.objects.create(nombre="CAT X")
        resumen, repetido = aplicar_paquete(documento, usuario=self.admin)
        self.assertTrue(repetido)
        self.assertEqual((resumen["aplicado"], resumen["pendiente"]), (1, 0))
        self.assertEqual(Tramite.objects.get().categoria.nombre, "CAT X")
