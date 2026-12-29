"""D44: «Plazos y alertas» (días con base legal, aviso por categoría, feriados, préstamo) y seguimiento de carpetas."""

from datetime import date, timedelta

from core import roles

from .alertas import carpetas_atrasadas, plazos
from .models import (AOP, Categoria, ConfiguracionLicencias, Feriado, PrestamoCarpeta, TipoDocumentoAmbiental,
                     TipoIngreso, Tramite)
from .tests import BaseLicencias


def formset(prefijo, filas, iniciales):
    datos = {f"{prefijo}-TOTAL_FORMS": str(len(filas)), f"{prefijo}-INITIAL_FORMS": str(iniciales),
             f"{prefijo}-MIN_NUM_FORMS": "0", f"{prefijo}-MAX_NUM_FORMS": "1000"}
    for i, fila in enumerate(filas):
        datos.update({f"{prefijo}-{i}-{k}": v for k, v in fila.items()})
    return datos


class PlazosYAlertasTests(BaseLicencias):
    def setUp(self):
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.director = self.usuario("director", roles.DIRECTOR_LICENCIAS)
        self.cat = Categoria.objects.create(nombre="CAT 4")

    def test_el_administrador_edita_con_base_legal_e_historial(self):
        self.client.force_login(self.admin)
        r = self.client.get("/licencias/plazos/")
        self.assertContains(r, "sin plazo configurado")
        r = self.client.post("/licencias/plazos/?seccion=categorias", formset("categorias", [
            {"id": self.cat.pk, "dias": "30", "dias_habiles": "on", "contar_desde": "presentacion", "dias_aviso": "10",
             "base_legal": "RPCA art. 25"}], 1))
        self.assertEqual(r.status_code, 302)
        self.cat.refresh_from_db()
        self.assertEqual((self.cat.dias, self.cat.dias_habiles, self.cat.dias_aviso, self.cat.base_legal),
                         (30, True, 10, "RPCA art. 25"))
        self.assertEqual(self.cat.history.first().history_user, self.admin)
        ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        consulta = list(TipoDocumentoAmbiental.objects.filter(activo=True))
        filas = [{"id": t.pk, "periodicidad": t.periodicidad, "base_legal": "RPCA art. 151" if t == ima else ""} for t in consulta]
        self.client.post("/licencias/plazos/?seccion=documentos", formset("documentos", filas, len(filas)))
        ima.refresh_from_db()
        self.assertEqual(ima.base_legal, "RPCA art. 151")
        self.client.post("/licencias/plazos/?seccion=feriados", formset("feriados", [
            {"fecha": "2027-01-22", "nombre": "Estado Plurinacional"}], 0))
        self.assertTrue(Feriado.objects.filter(fecha=date(2027, 1, 22)).exists())
        self.client.post("/licencias/plazos/?seccion=general", {"dias_aviso": "5", "dias_prestamo": "7",
                                                                "base_legal_prestamo": "Reglamento de archivo"})
        self.assertEqual(ConfiguracionLicencias.actual().dias_prestamo, 7)
        r = self.client.get("/licencias/plazos/?seccion=historial")
        self.assertContains(r, "RPCA art. 25")
        self.assertContains(r, "Estado Plurinacional")

    def test_el_director_consulta_y_no_edita(self):
        self.client.force_login(self.director)
        r = self.client.get("/licencias/plazos/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "<fieldset disabled>")
        self.assertEqual(self.client.post("/licencias/plazos/?seccion=general", {"dias_prestamo": "1"}).status_code, 403)
        self.client.force_login(self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS))
        self.assertEqual(self.client.get("/licencias/plazos/").status_code, 403)

    def test_aviso_propio_de_la_categoria(self):
        hoy = date(2026, 11, 2)
        self.cat.dias, self.cat.dias_aviso = 30, 15
        self.cat.save()
        aop = AOP.objects.create(nombre="Planta")
        Tramite.objects.create(aop=aop, categoria=self.cat, fecha_presentacion=hoy - timedelta(days=18))  # vence en 12
        self.assertEqual(len(plazos(hoy)[1]), 1, "con su aviso de 15 días ya está por vencer")
        self.cat.dias_aviso = None
        self.cat.save()
        self.assertEqual(len(plazos(hoy)[1]), 0, "con el aviso general (5) todavía no")


class CarpetasTests(BaseLicencias):
    def setUp(self):
        self.funcionario = self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS)
        self.director = self.usuario("director", roles.DIRECTOR_LICENCIAS)
        self.aop = AOP.objects.create(nombre="Edificio Mirador")

    def prestar(self, **extra):
        datos = {"fecha_prestamo": date.today().isoformat(), "solicitante": "Ing. Vargas", "tipo": "tecnico",
                 "motivo": "Informe de inspección", "ci_ce_informe": "CI-123/2026", **extra}
        return self.client.post(f"/licencias/aop/{self.aop.pk}/prestar/", datos, follow=True)

    def test_prestar_y_devolver(self):
        self.client.force_login(self.funcionario)
        self.assertContains(self.client.get(f"/licencias/aop/{self.aop.pk}/"), "Prestar carpeta")
        self.prestar()
        p = PrestamoCarpeta.objects.get()
        self.assertEqual((p.solicitante, p.registrado_por, p.fecha_devolucion), ("Ing. Vargas", self.funcionario, None))
        r = self.prestar(solicitante="Otra persona")
        self.assertContains(r, "ya está prestada")
        self.assertEqual(PrestamoCarpeta.objects.count(), 1)
        self.assertContains(self.client.get("/licencias/carpetas/"), "Ing. Vargas")
        self.client.post(f"/licencias/carpetas/devolver/{p.pk}/", {"fecha_devolucion": date.today().isoformat()})
        p.refresh_from_db()
        self.assertEqual((p.fecha_devolucion, p.recibido_por), (date.today(), self.funcionario))
        self.prestar(solicitante="Abg. Rojas", tipo="legal")
        self.assertEqual(PrestamoCarpeta.objects.count(), 2, "devuelta, se puede volver a prestar")

    def test_fechas_no_validas(self):
        self.client.force_login(self.funcionario)
        self.assertContains(self.prestar(fecha_prestamo=(date.today() + timedelta(days=2)).isoformat()), "futura")
        self.prestar(fecha_prestamo=(date.today() - timedelta(days=3)).isoformat())
        p = PrestamoCarpeta.objects.get()
        self.client.post(f"/licencias/carpetas/devolver/{p.pk}/", {"fecha_devolucion": (date.today() - timedelta(days=5)).isoformat()})
        p.refresh_from_db()
        self.assertIsNone(p.fecha_devolucion)

    def test_el_director_no_presta(self):
        self.client.force_login(self.director)
        self.assertNotContains(self.client.get(f"/licencias/aop/{self.aop.pk}/"), "Prestar carpeta")
        self.assertEqual(self.prestar().status_code, 403)
        self.assertEqual(self.client.get("/licencias/carpetas/?vista=movimientos").status_code, 200, "consulta los informes")

    def test_alerta_de_carpeta_fuera_de_plazo(self):
        hace = date.today() - timedelta(days=20)
        PrestamoCarpeta.objects.create(aop=self.aop, fecha_prestamo=hace, solicitante="Ing. Vargas",
                                       registrado_por=self.funcionario)
        self.assertEqual(len(carpetas_atrasadas()), 1, "plazo general de 15 días")
        conf = ConfiguracionLicencias.actual()
        conf.dias_prestamo = 30
        conf.save()
        self.assertEqual(len(carpetas_atrasadas()), 0)
        conf.dias_prestamo = 10
        conf.save()
        self.client.force_login(self.funcionario)
        r = self.client.get("/licencias/alertas/?seccion=carpetas")
        self.assertContains(r, "Edificio Mirador")
        self.assertEqual(r.context["secciones"][3][2], 1)

    def test_movimientos_filtros_y_excel(self):
        PrestamoCarpeta.objects.create(aop=self.aop, fecha_prestamo=date(2026, 10, 1), fecha_devolucion=date(2026, 10, 5),
                                       solicitante="Ing. Vargas", registrado_por=self.funcionario)
        otra = AOP.objects.create(nombre="Galpón Sur")
        PrestamoCarpeta.objects.create(aop=otra, fecha_prestamo=date(2026, 12, 1), solicitante="Abg. Rojas", tipo="legal",
                                       registrado_por=self.funcionario)
        self.client.force_login(self.director)
        r = self.client.get("/licencias/carpetas/?vista=movimientos&persona=rojas")
        self.assertEqual(len(r.context["movimientos"]), 1)
        r = self.client.get("/licencias/carpetas/?vista=movimientos&desde=2026-11-01")
        self.assertEqual(len(r.context["movimientos"]), 1)
        r = self.client.get("/licencias/carpetas/?vista=movimientos&estado=devueltas&aop=mirador")
        self.assertEqual(len(r.context["movimientos"]), 1)
        r = self.client.get("/licencias/carpetas/?vista=movimientos&excel=1")
        self.assertEqual(r["Content-Type"].split(";")[0], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class HojaBibliotecaTests(BaseLicencias):
    def test_hoja_con_lo_que_existe(self):
        usuario = self.usuario("director", roles.DIRECTOR_LICENCIAS)
        aop = AOP.objects.create(nombre="Estación de servicio Norte")
        daa = Categoria.objects.create(nombre="DAA", es_final=True)
        obs = Categoria.objects.create(nombre="OBS.")
        apr = Categoria.objects.create(nombre="Aprobado", es_final=True)
        ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        renovacion = TipoIngreso.objects.get(clave="renovacion")
        Tramite.objects.create(aop=aop, categoria=daa, codigo_licencia="DAA-007/2020", fecha_resultado=date(2020, 5, 4),
                               fecha_presentacion=date(2020, 3, 1), observaciones="Falta plano de ubicación")
        Tramite.objects.create(aop=aop, tipo_documento=ima, categoria=obs, fecha_presentacion=date(2021, 4, 1),
                               fecha_resultado=date(2021, 5, 3))
        Tramite.objects.create(aop=aop, tipo_documento=ima, categoria=apr, fecha_presentacion=date(2021, 6, 1),
                               fecha_resultado=date(2021, 7, 9))
        Tramite.objects.create(aop=aop, tipo_documento=ima, categoria=apr, fecha_presentacion=date(2022, 4, 1))
        Tramite.objects.create(aop=aop, tipo_ingreso=renovacion, fecha_presentacion=date(2024, 6, 1))
        Tramite.objects.create(aop=aop, tipo_documento=ima, categoria=obs, fecha_presentacion=date(2025, 4, 1),
                               fecha_resultado=date(2025, 4, 20))
        Tramite.objects.create(aop=aop, tipo_documento=ima, fecha_presentacion=date(2026, 4, 1))  # en trámite: no va
        PrestamoCarpeta.objects.create(aop=aop, fecha_prestamo=date(2026, 1, 10), solicitante="Ing. Vargas", motivo="IMA 2025",
                                       registrado_por=usuario)
        self.client.force_login(usuario)
        r = self.client.get(f"/licencias/aop/{aop.pk}/hoja-biblioteca/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "DAA-007/2020")
        self.assertEqual(r.context["imas"], {"APR": "09/07/2021; 01/04/2022", "OBS": "03/05/2021"})
        self.assertEqual(r.context["imas_renovacion"], {"APR": "", "OBS": "20/04/2025"})
        self.assertContains(r, "Falta plano de ubicación")
        self.assertContains(r, "IMA 2025")
        r = self.client.get(f"/licencias/aop/{aop.pk}/hoja-biblioteca/?excel=1")
        self.assertEqual(r.status_code, 200)
