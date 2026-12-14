"""Etapa 11.5: revisor de datos (§11.6)."""

import io
from datetime import date, timedelta

from django.core.management import call_command

from core import roles
from core.tests import cuadrado
from territorio.models import Municipio, Provincia, Region

from . import carga, revision
from .models import AOP, Categoria, Equivalencia, TipoIngreso, Tramite
from .tests import BaseLicencias

URL = "/licencias/revision/"


class BaseRevision(BaseLicencias):
    def setUp(self):
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.client.force_login(self.admin)
        region = Region.objects.create(nombre="Metropolitana")
        self.cochabamba = Municipio.objects.create(
            nombre="Cochabamba", codigo_ine="030101", region=region, geom=cuadrado(0),
            provincia=Provincia.objects.create(nombre="Cercado", codigo="0301"))
        self.aop = AOP.objects.create(nombre="Granja Avícola El Sol")


class ListasTests(BaseRevision):
    def test_agrupa_variantes_y_agregar_corrige_todos_con_historial(self):
        for texto in ("OBS.", "obs", "OBS", "Obs."):
            Tramite.objects.create(aop=self.aop, texto_original={"categoria": texto})
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "CD CAT 4"})
        grupos = revision.pendientes_lista("categoria")
        self.assertEqual([(g.clave, g.cantidad) for g in grupos], [("obs", 4), ("cd cat 4", 1)])
        self.assertIn(grupos[0].muestra, ("OBS.", "obs", "OBS", "Obs."))

        r = self.client.get(URL)
        self.assertContains(r, "Todavía no hay valores en la configuración")
        r = self.client.post(URL, {"seccion": "categoria", "accion": "agregar", "clave": "obs", "nombre": "Observado"}, follow=True)
        self.assertContains(r, "«Observado» agregado a la configuración; 4 trámites corregidos.")
        observado = Categoria.objects.get(nombre="Observado")
        self.assertEqual(Tramite.objects.filter(categoria=observado).count(), 4)
        self.assertTrue(Equivalencia.objects.filter(campo="categoria", texto="obs", valor_id=observado.pk).exists())
        h = Tramite.objects.filter(categoria=observado).first().history.first()
        self.assertEqual((h.history_user, h.history_change_reason), (self.admin, "Revisor de datos"))

        # Lo que llegue después escrito igual se asigna solo (fila para pegar o importación).
        fila = carga.convertir_fila(1, {"aop": "Otra AOP", "categoria": "Obs ."}, "tramites", carga.Contexto())
        self.assertEqual(fila.datos["categoria"], observado)

    def test_asignar_abreviatura_a_un_valor_existente(self):
        cat4 = Categoria.objects.create(nombre="CAT 4", dias=10)
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "cat-4 cd"})
        g = revision.pendientes_lista("categoria")[0]
        r = self.client.post(URL, {"seccion": "categoria", "accion": "asignar", "clave": g.clave, "valor": cat4.pk,
                                   "muestra": g.muestra}, follow=True)
        self.assertContains(r, "«cat-4 cd» → CAT 4: 1 trámites corregidos.")
        self.assertFalse(revision.pendientes_lista("categoria"))
        self.assertContains(r, "No hay nada pendiente")

    def test_asignar_sin_elegir_valor_avisa(self):
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "X"})
        r = self.client.post(URL, {"seccion": "categoria", "accion": "asignar", "clave": "x", "valor": ""}, follow=True)
        self.assertContains(r, "Elija un valor de la lista.")

    def test_agregar_un_nombre_que_ya_existe_avisa(self):
        Categoria.objects.create(nombre="DAA")
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "D.A.A."})
        r = self.client.post(URL, {"seccion": "categoria", "accion": "agregar", "clave": "d a a", "nombre": "daa"}, follow=True)
        self.assertContains(r, "Ya existe «DAA».")

    def test_textos_que_ya_coinciden_tras_agregar_en_configuracion(self):
        for _ in range(3):
            Tramite.objects.create(aop=self.aop, texto_original={"categoria": "CAT 3"})
        Categoria.objects.create(nombre="Cat 3", dias=20)  # se agregó en Configuración después de la carga
        r = self.client.get(URL)
        self.assertContains(r, "3 trámites tienen un texto que <strong>ya coincide</strong>")
        r = self.client.post(URL, {"seccion": "categoria", "accion": "coincidentes"}, follow=True)
        self.assertContains(r, "3 trámites asignados")
        self.assertEqual(Tramite.objects.filter(categoria__nombre="Cat 3").count(), 3)

    def test_tipo_de_ingreso_movido_al_importar_no_es_pendiente_de_categoria(self):
        tipo, _ = TipoIngreso.objects.get_or_create(clave="reingreso", defaults={"nombre": "Reingreso"})
        Tramite.objects.create(aop=self.aop, tipo_ingreso=tipo, texto_original={"categoria": "REINGRESO"})
        self.assertEqual(revision.pendientes_lista("categoria"), [])


class MunicipioYTextoTests(BaseRevision):
    def test_municipio_escrito_distinto_se_agrega_a_la_aop(self):
        Tramite.objects.create(aop=self.aop, texto_original={"municipios": "Cbba y Sacaba"})
        grupos = revision.pendientes_municipio()
        self.assertEqual([g.muestra for g in grupos], ["Cbba", "Sacaba"])
        self.assertEqual(grupos[0].sugerencias, [self.cochabamba])
        r = self.client.post(URL, {"seccion": "municipio", "accion": "asignar", "clave": "cbba", "valor": self.cochabamba.pk,
                                   "muestra": "Cbba"}, follow=True)
        self.assertContains(r, "«Cbba» → Cochabamba: agregado a 1 AOP.")
        self.assertEqual(list(self.aop.municipios.all()), [self.cochabamba])
        self.assertEqual([g.muestra for g in revision.pendientes_municipio()], ["Sacaba"])

    def test_unificar_tecnico(self):
        for nombre in ("JUAN PEREZ", "Juan Pérez", "JUAN PEREZ", "J. Perez"):
            Tramite.objects.create(aop=self.aop, tecnico=nombre)
        grupos = revision.pendientes_texto("tecnico")
        juan = next(g for g in grupos if g.clave == "juan perez")
        self.assertEqual((juan.cantidad, len(juan.formas)), (3, 2))
        j = next(g for g in grupos if g.clave == "j perez")
        self.assertEqual(j.sugerencias, ["JUAN PEREZ"])
        r = self.client.post(URL, {"seccion": "tecnico", "accion": "unificar", "clave": "j perez", "nombre": "Juan Pérez"},
                             follow=True)
        self.assertContains(r, "1 trámites corregidos")
        self.client.post(URL, {"seccion": "tecnico", "accion": "unificar", "clave": "juan perez", "nombre": "Juan Pérez"})
        self.assertEqual(set(Tramite.objects.values_list("tecnico", flat=True)), {"Juan Pérez"})
        fila = carga.convertir_fila(1, {"aop": "Otra", "tecnico": "J PEREZ"}, "tramites", carga.Contexto())
        self.assertEqual(fila.datos["tecnico"], "Juan Pérez")


class ControlesYPermisosTests(BaseRevision):
    def test_otros_controles(self):
        Categoria.objects.create(nombre="CAT 4")  # sin días
        hoy = date.today()
        for _ in range(2):
            Tramite.objects.create(aop=self.aop, numero="15", fecha_presentacion=hoy, texto_original={})
        Tramite.objects.create(aop=self.aop, numero="16", fecha_presentacion=hoy + timedelta(days=40), texto_original={})
        mes_otro = 1 if hoy.month != 1 else 2
        Tramite.objects.create(aop=self.aop, numero="17", fecha_presentacion=hoy, texto_original={"mes": str(mes_otro)})
        c = revision.controles()
        self.assertEqual([c_.nombre for c_, _ in c["sin_dias"]], ["CAT 4"])
        self.assertEqual((c["repetidos"]["grupos"], c["repetidos"]["tramites"]), (1, 2))
        self.assertEqual(c["futuras"]["total"], 1)
        self.assertEqual(c["mes_distinto"]["total"], 1)
        r = self.client.get(URL + "?seccion=controles")
        self.assertContains(r, "Números de folder repetidos")
        self.assertContains(r, "CAT 4 — 0 trámites")

    def test_solo_el_administrador_de_licencias(self):
        self.client.force_login(self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS))
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.client.post(URL, {"seccion": "categoria", "accion": "coincidentes"}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/licencias/"), 'href="/licencias/revision/"')
        for seccion, _ in revision.SECCIONES:
            self.assertEqual(self.client.get(f"{URL}?seccion={seccion}").status_code, 200, seccion)

    def test_comando(self):
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "OBS."})
        salida = io.StringIO()
        call_command("revisar_licencias", stdout=salida)
        self.assertIn("1  OBS.", salida.getvalue())
        self.assertIn("Números de folder repetidos", salida.getvalue())
