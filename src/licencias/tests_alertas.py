"""Etapa 11.6: alertas (§11.5)."""

from datetime import date, timedelta

from django.core.cache import cache

from core import roles

from . import alertas
from .models import AOP, Categoria, Feriado, TipoDocumentoAmbiental, Tramite
from .tests import BaseLicencias

URL = "/licencias/alertas/"
HOY = date.today()


class BaseAlertas(BaseLicencias):
    def setUp(self):
        cache.clear()
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.client.force_login(self.admin)
        self.cat4 = Categoria.objects.create(nombre="CAT 4", dias=10)
        self.ma = TipoDocumentoAmbiental.objects.get(sigla="MA")
        self.ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        self.aop = AOP.objects.create(nombre="Granja Avícola El Sol")

    def tramite(self, dias_atras, categoria=None, tipo=None, aop=None, **datos):
        return Tramite.objects.create(aop=aop or self.aop, categoria=categoria or self.cat4, tipo_documento=tipo or self.ma,
                                      fecha_presentacion=HOY - timedelta(days=dias_atras), **datos)


class PlazosTests(BaseAlertas):
    def test_vencido_por_vencer_y_sin_alerta(self):
        vencido = self.tramite(15, aop=AOP.objects.create(nombre="A"))
        por_vencer = self.tramite(7, aop=AOP.objects.create(nombre="B"))  # vence en 3 días (aviso: 5)
        self.tramite(1, aop=AOP.objects.create(nombre="C"))  # vence en 9 días: todavía no avisa
        self.tramite(30, categoria=Categoria.objects.create(nombre="Licencia", dias=10, es_final=True), aop=AOP.objects.create(nombre="D"))
        self.tramite(30, categoria=Categoria.objects.create(nombre="OBS"), aop=AOP.objects.create(nombre="E"))  # sin días
        vencidos, avisos = alertas.plazos()
        self.assertEqual([(p.id, p.dias) for p in vencidos], [(vencido.pk, 5)])
        self.assertEqual([(p.id, p.dias) for p in avisos], [(por_vencer.pk, 3)])

    def test_cuenta_desde_el_resultado_y_en_dias_habiles(self):
        obs = Categoria.objects.create(nombre="Observado", dias=10, contar_desde=Categoria.RESULTADO)
        t = self.tramite(40, categoria=obs, fecha_resultado=HOY - timedelta(days=11))
        self.assertEqual([p.id for p in alertas.plazos()[0]], [t.pk], "cuenta desde el resultado, no desde la presentación")
        obs.dias_habiles = True
        obs.save()
        # 10 días hábiles desde hace 11 días corridos todavía no vencen (hay al menos un fin de semana en medio).
        self.assertEqual(alertas.plazos()[0], [])
        sin_resultado = self.tramite(40, categoria=obs, aop=AOP.objects.create(nombre="Sin resultado"))
        self.assertNotIn(sin_resultado.pk, [p.id for p in alertas.plazos()[0] + alertas.plazos()[1]])

    def test_feriado_corre_el_vencimiento(self):
        c = Categoria.objects.create(nombre="Hábiles", dias=1, dias_habiles=True)
        lunes = HOY - timedelta(days=HOY.weekday() + 7)  # lunes de la semana pasada
        t = Tramite.objects.create(aop=self.aop, categoria=c, tipo_documento=self.ma, fecha_presentacion=lunes)
        self.assertEqual(alertas.plazos()[0][0].vence, lunes + timedelta(days=1))
        Feriado.objects.create(fecha=lunes + timedelta(days=1), nombre="Feriado")
        self.assertEqual(alertas.plazos()[0][0].vence, lunes + timedelta(days=2))
        self.assertEqual(alertas.plazos()[0][0].id, t.pk)

    def test_superado_por_un_tramite_posterior_del_mismo_tipo(self):
        observado = self.tramite(60)
        self.assertEqual([p.id for p in alertas.plazos()[0]], [observado.pk])
        self.tramite(2, tipo=self.ima)  # otro tipo de documento: no lo resuelve
        self.assertEqual([p.id for p in alertas.plazos()[0]], [observado.pk])
        reingreso = self.tramite(3, categoria=Categoria.objects.create(nombre="En revisión"))
        self.assertEqual(alertas.plazos()[0], [], "el reingreso de la misma AOP y tipo lo supera")
        # En la tabla tampoco se resalta.
        r = self.client.get("/licencias/")
        self.assertNotContains(r, 'class="vencido"')
        reingreso.delete()
        self.assertContains(self.client.get("/licencias/"), 'class="vencido"')

    def test_sin_tipo_lo_supera_cualquier_tramite_posterior(self):
        t = self.tramite(60, tipo=None)
        Tramite.objects.filter(pk=t.pk).update(tipo_documento=None)
        self.tramite(2, tipo=self.ima)
        self.assertEqual(alertas.plazos()[0], [])

    def test_papelera_no_alerta(self):
        self.tramite(60, eliminado=True)
        self.assertEqual(alertas.plazos(), ([], []))


class AnualesTests(BaseAlertas):
    def test_presento_el_anio_pasado_y_no_este(self):
        pendiente = AOP.objects.create(nombre="Minera Pendiente")
        al_dia = AOP.objects.create(nombre="Minera al día")
        antigua = AOP.objects.create(nombre="Minera cerrada")
        t = Tramite.objects.create(aop=pendiente, tipo_documento=self.ima, fecha_presentacion=date(HOY.year - 1, 3, 1))
        Tramite.objects.create(aop=pendiente, tipo_documento=self.ima, fecha_presentacion=date(HOY.year - 2, 3, 1))
        Tramite.objects.create(aop=al_dia, tipo_documento=self.ima, fecha_presentacion=date(HOY.year - 1, 3, 1))
        Tramite.objects.create(aop=al_dia, tipo_documento=self.ima, fecha_presentacion=date(HOY.year, 1, 2))
        Tramite.objects.create(aop=antigua, tipo_documento=self.ima, fecha_presentacion=date(HOY.year - 5, 3, 1))
        Tramite.objects.create(aop=antigua, tipo_documento=self.ma, fecha_presentacion=date(HOY.year - 1, 3, 1))  # no anual
        self.assertEqual([(a.aop, a.tipo, a.tramite_id) for a in alertas.anuales_pendientes()], [("Minera Pendiente", "IMA", t.pk)])


class PaginaTests(BaseAlertas):
    def test_pagina_contador_y_excel(self):
        vencido = self.tramite(15, numero="0042")
        self.tramite(5, aop=AOP.objects.create(nombre="Por vencer"))
        Tramite.objects.create(aop=AOP.objects.create(nombre="Minera"), tipo_documento=self.ima,
                               fecha_presentacion=date(HOY.year - 1, 3, 1))
        Tramite.objects.create(aop=self.aop, texto_original={"categoria": "CD CAT 4"})  # sin fecha: no alerta

        r = self.client.get(URL)
        self.assertContains(r, "Vencidos <span class=\"cuenta\">1</span>", html=False)
        self.assertContains(r, f'href="/licencias/{vencido.pk}/"')
        self.assertContains(r, "<td class=\"num\">5</td>", html=False)
        self.assertContains(r, 'class="insignia">2<', msg_prefix="barra: 1 vencido + 1 documento anual")
        self.assertContains(self.client.get(URL, {"seccion": "por_vencer"}), "Por vencer")
        self.assertContains(self.client.get(URL, {"seccion": "anuales"}), "Minera")
        r = self.client.get(URL, {"seccion": "revisar"})
        self.assertContains(r, "<strong>1</strong> trámites tienen")
        self.assertContains(self.client.get(URL, {"anio": HOY.year - 3}), "No hay trámites vencidos")

        r = self.client.get(URL, {"excel": "1"})
        self.assertEqual(r["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    def test_contador_se_actualiza_al_cambiar_la_configuracion(self):
        self.tramite(15)
        self.assertEqual(alertas.contador()["vencidos"], 1)
        self.cat4.dias = 30
        self.cat4.save()
        self.assertEqual(alertas.contador()["vencidos"], 0, "la señal borra la caché")

    def test_sin_dias_configurados_avisa(self):
        Categoria.objects.update(dias=None)
        self.assertContains(self.client.get(URL), "Ninguna categoría tiene <strong>días</strong>")

    def test_funcionario_ve_alertas_sin_columnas_ocultas_ni_revisor(self):
        self.tramite(15, tecnico="Ing. Soliz")
        self.client.force_login(self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS))
        r = self.client.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Granja Avícola El Sol")
        self.assertNotContains(r, "Ing. Soliz", msg_prefix="el técnico no está entre sus columnas")
        self.assertNotContains(r, "seccion=revisar")
        self.assertContains(self.client.get("/licencias/"), 'href="/licencias/alertas/"')

    def test_sin_rol_de_licencias_no_entra(self):
        self.client.force_login(self.usuario("proyectos", roles.TECNICO))
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertNotContains(self.client.get("/mi-cuenta/"), "/licencias/alertas/")
