"""D40: Administrador, Director (solo lectura e informes) y Funcionario (columnas limitadas, marca la entrega)."""

from datetime import date

from core import roles

from .models import AOP, ConfiguracionLicencias, TipoDocumentoAmbiental, Tramite
from .tests import BaseLicencias


class RolesD40Tests(BaseLicencias):
    def setUp(self):
        self.ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        self.aop = AOP.objects.create(nombre="Planta de áridos Sacaba")
        self.t = Tramite.objects.create(aop=self.aop, numero="7", tipo_documento=self.ima, tecnico="Ing. Vargas",
                                        fecha_presentacion=date(2026, 11, 2), observaciones="nota interna")
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.director = self.usuario("director", roles.DIRECTOR_LICENCIAS)
        self.funcionario = self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS)
        config = ConfiguracionLicencias.actual()
        config.columnas_funcionario = ["numero", "aop", "fecha_presentacion"]
        config.save()

    def test_director_ve_todo_pero_no_edita(self):
        self.assertFalse(self.director.has_perm("licencias.change_tramite"))
        self.assertTrue(self.director.has_perm("licencias.view_tramite"))
        self.client.force_login(self.director)
        r = self.client.get("/licencias/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Técnico", msg_prefix="ve todas las columnas")
        self.assertNotContains(r, 'href="/licencias/nuevo/"')
        self.assertEqual(self.client.get("/licencias/nuevo/").status_code, 403)
        self.assertEqual(self.client.get("/licencias/excel/").status_code, 200, "saca informes")
        self.assertEqual(self.client.get("/licencias/alertas/").status_code, 200)
        self.client.post(f"/licencias/{self.t.pk}/", {"numero": "999", "aop_nombre": self.aop.nombre})
        self.t.refresh_from_db()
        self.assertEqual(self.t.numero, "7", "el servidor rechaza el guardado del Director")
        self.assertEqual(self.client.post(f"/licencias/{self.t.pk}/eliminar/", {"motivo": "x"}).status_code, 403)
        for ruta in ("/licencias/configuracion/", "/licencias/importar/", "/licencias/revision/"):
            self.assertEqual(self.client.get(ruta).status_code, 403, ruta)

    def test_funcionario_ve_y_marca_la_entrega_aunque_no_este_configurada(self):
        self.client.force_login(self.funcionario)
        r = self.client.get("/licencias/")
        self.assertContains(r, "Entrega al cliente")
        self.assertContains(r, "En curso")
        self.assertNotContains(r, "nota interna", msg_prefix="las columnas no habilitadas no se ven")
        formulario = self.client.get(f"/licencias/{self.t.pk}/")
        self.assertContains(formulario, 'name="entregado"')
        self.assertNotContains(formulario, 'name="observaciones"')

    def test_filtro_de_entrega(self):
        Tramite.objects.create(aop=self.aop, numero="8", tipo_documento=self.ima, entregado=True,
                               fecha_presentacion=date(2026, 11, 3))
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/licencias/?entrega=entregado").context["total"], 1)
        self.assertEqual(self.client.get("/licencias/?entrega=en_curso").context["total"], 1)
        self.assertEqual(self.client.get("/licencias/").context["total"], 2)
