import json
from datetime import date
from decimal import Decimal

from django.contrib.gis.geos import Point

from core import roles
from core.models import Usuario
from proyectos.models import Avance, Desembolso, Financiamiento, Geometria
from proyectos.tests import Base


class VisorApiTests(Base):
    def setUp(self):
        super().setUp()
        self.propio = self.proyecto(nombre="Riego Punata", municipios=[self.m1, self.m2], gestion=2026)
        self.ajeno = self.proyecto(nombre="Riego Lejano", municipios=[self.m3])
        self.g1 = Geometria.objects.create(proyecto=self.propio, tipo_elemento=self.toma, geom=Point(0.5, 0.5, srid=4326))
        self.g2 = Geometria.objects.create(proyecto=self.ajeno, tipo_elemento=self.toma, geom=Point(5.5, 0.5, srid=4326))
        self.tec = self.usuario("tec", roles.TECNICO, unidades=[self.riego])
        self.enc = self.usuario("enc", roles.ENCARGADO_MUNICIPAL, municipios=[self.m1])

    def json(self, metodo, url, datos=None):
        return getattr(self.client, metodo)(url, json.dumps(datos) if datos is not None else None,
                                            content_type="application/json")

    def test_pagina_requiere_login(self):
        self.assertEqual(self.client.get("/visor/").status_code, 302)
        self.client.force_login(self.enc)
        r = self.client.get("/visor/")
        self.assertContains(r, "visor/js/app")

    def test_config(self):
        self.client.force_login(self.enc)
        c = self.client.get("/visor/api/config/").json()
        self.assertEqual([m["nombre"] for m in c["municipios"]], ["Punata"])
        self.assertFalse(c["permisos"]["crear_geometria"])
        self.assertTrue(c["mapas_base"][0]["url"].startswith("https://tile.openstreetmap.org"))
        self.assertEqual(len(c["extension"]), 4)
        self.client.force_login(self.tec)
        c = self.client.get("/visor/api/config/").json()
        self.assertTrue(c["permisos"]["crear_geometria"])
        self.assertEqual({t["nombre"] for t in c["tipos_elemento"]}, {"Toma de agua", "Canal", "Área de riego"})
        self.assertEqual(c["gestiones"], [{"id": 2026, "nombre": "2026"}], "solo gestiones con proyectos (sin las vacías)")
        self.proyecto(nombre="Otro", municipios=[self.m3], gestion=2019)
        anios = [g["id"] for g in self.client.get("/visor/api/config/").json()["gestiones"]]
        self.assertEqual(anios, [2026, 2019], "la más reciente primero")
        self.client.force_login(self.enc)
        self.assertEqual([g["id"] for g in self.client.get("/visor/api/config/").json()["gestiones"]], [2026],
                         "respeta el alcance: el encargado de Punata no ve la gestión 2019 de otro municipio")

    def test_geometrias_respetan_alcance_y_filtros(self):
        self.client.force_login(self.enc)
        ids = [f["id"] for f in self.client.get("/visor/api/geometrias/").json()["features"]]
        self.assertEqual(ids, [self.g1.id])
        self.client.force_login(self.tec)
        self.assertEqual(len(self.client.get("/visor/api/geometrias/").json()["features"]), 2)
        filtrado = self.client.get("/visor/api/geometrias/", {"municipio": self.m3.id}).json()["features"]
        self.assertEqual([f["id"] for f in filtrado], [self.g2.id])
        varios = self.client.get("/visor/api/geometrias/", {"municipio": f"{self.m1.id},{self.m3.id}"}).json()["features"]
        self.assertEqual(sorted(f["id"] for f in varios), sorted([self.g1.id, self.g2.id]), "varios valores = cualquiera de ellos")
        self.assertEqual(len(self.client.get("/visor/api/geometrias/", {"municipio": "x,"}).json()["features"]), 2, "basura se ignora")
        en_caja = self.client.get("/visor/api/geometrias/", {"bbox": "0,0,1,1"}).json()["features"]
        self.assertEqual([f["id"] for f in en_caja], [self.g1.id])
        self.assertEqual(self.client.get("/visor/api/geometrias/", {"bbox": "x"}).status_code, 400)

    def test_crear_editar_y_borrar_geometria(self):
        self.client.force_login(self.tec)
        r = self.json("post", "/visor/api/geometrias/", {
            "proyecto": self.propio.id, "tipo_elemento": self.canal.id, "nombre": "Canal principal",
            "geometry": {"type": "LineString", "coordinates": [[0.2, 0.2], [1.5, 0.5]]}})
        self.assertEqual(r.status_code, 201, r.content)
        nueva = r.json()["id"]
        r = self.json("patch", f"/visor/api/geometrias/{nueva}/", {
            "geometry": {"type": "LineString", "coordinates": [[0.3, 0.3], [1.6, 0.6]]}, "nombre": "Canal 1"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Geometria.objects.get(pk=nueva).nombre, "Canal 1")
        self.assertEqual(self.json("delete", f"/visor/api/geometrias/{nueva}/").status_code, 200)
        self.assertFalse(Geometria.objects.filter(pk=nueva).exists())

    def test_validaciones_al_crear(self):
        self.client.force_login(self.tec)
        r = self.json("post", "/visor/api/geometrias/", {  # una toma es un punto, no una línea
            "proyecto": self.propio.id, "tipo_elemento": self.toma.id,
            "geometry": {"type": "LineString", "coordinates": [[0.2, 0.2], [0.4, 0.4]]}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("geom", r.json()["detalle"])
        r = self.json("post", "/visor/api/geometrias/", {
            "proyecto": self.propio.id, "tipo_elemento": self.toma.id, "geometry": {"type": "Point", "coordinates": [40, 40]}})
        self.assertEqual(r.status_code, 400, "fuera del departamento")
        self.assertEqual(self.json("post", "/visor/api/geometrias/", {"proyecto": self.propio.id}).status_code, 400)

    def test_municipios_se_completan_desde_la_geometria(self):
        sin_municipio = self.proyecto(nombre="Nuevo")
        self.client.force_login(self.tec)
        self.json("post", "/visor/api/geometrias/", {
            "proyecto": sin_municipio.id, "tipo_elemento": self.canal.id,
            "geometry": {"type": "LineString", "coordinates": [[0.5, 0.5], [1.5, 0.5]]}})
        self.assertEqual(set(sin_municipio.municipios.all()), {self.m1, self.m2})

    def test_encargado_no_dibuja_ni_toca_lo_ajeno(self):
        self.client.force_login(self.enc)
        r = self.json("post", "/visor/api/geometrias/", {
            "proyecto": self.propio.id, "tipo_elemento": self.toma.id, "geometry": {"type": "Point", "coordinates": [0.5, 0.5]}})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.json("patch", f"/visor/api/geometrias/{self.g1.id}/", {"nombre": "x"}).status_code, 403)
        self.assertEqual(self.json("delete", f"/visor/api/geometrias/{self.g2.id}/").status_code, 404, "ajeno = inexistente")

    def test_tecnico_no_dibuja_en_proyecto_fuera_de_alcance(self):
        de_residuos = self.proyecto(unidad=self.residuos, municipios=[self.m1])
        self.client.force_login(self.tec)
        r = self.json("post", "/visor/api/geometrias/", {
            "proyecto": de_residuos.id, "tipo_elemento": self.toma.id, "geometry": {"type": "Point", "coordinates": [0.5, 0.5]}})
        self.assertEqual(r.status_code, 404)

    def test_tabla_con_totales_sin_duplicar(self):
        f = Financiamiento.objects.create(proyecto=self.propio, entidad=self.gadc, monto_comprometido=Decimal("1000"))
        Financiamiento.objects.create(proyecto=self.propio, entidad=self.gam, monto_comprometido=Decimal("500"))
        Desembolso.objects.create(financiamiento=f, fecha=date(2026, 2, 1), monto=Decimal("300"))
        Avance.objects.create(proyecto=self.propio, fecha=date(2026, 1, 1), fisico_pct=Decimal("10"))
        Avance.objects.create(proyecto=self.propio, fecha=date(2026, 3, 1), fisico_pct=Decimal("40"))
        self.client.force_login(self.tec)
        filas = {x["id"]: x for x in self.client.get("/visor/api/proyectos/").json()["filas"]}
        fila = filas[self.propio.id]  # proyecto en 2 municipios: el monto NO se duplica
        self.assertEqual((fila["costo_total"], fila["desembolsado"], fila["avance_financiero"], fila["avance_fisico"]),
                         (1500.0, 300.0, 20.0, 40.0))
        self.assertEqual(fila["municipios"], "Punata, Tacachi")
        self.assertEqual(sorted(fila["municipio_ids"]), sorted([self.m1.id, self.m2.id]), "para el relleno de lo filtrado")
        self.assertEqual(filas[self.ajeno.id]["costo_total"], 0.0)
        por_municipio = self.client.get("/visor/api/proyectos/", {"municipio": self.m2.id}).json()["filas"]
        self.assertEqual([x["id"] for x in por_municipio], [self.propio.id])

    def test_resumen_para_la_leyenda(self):
        from proyectos.models import Indicador, Medicion, TipoProyecto
        tanques = TipoProyecto.objects.create(nombre="Tanques", unidad=self.riego)
        self.propio.tipo = tanques
        self.propio.save()
        sin_ubicacion = self.proyecto(nombre="Sin dibujo", municipios=[self.m1], gestion=2026)
        Geometria.objects.create(proyecto=self.propio, tipo_elemento=self.area,
                                 geom=Point(0.5, 0.5, srid=4326).buffer(0.1))
        plantines = Indicador.objects.create(nombre="Plantines", unidad_medida="plantines")
        Medicion.objects.create(proyecto=self.propio, indicador=plantines, momento=Medicion.META, fecha=date(2026, 1, 1), valor=100)
        Medicion.objects.create(proyecto=self.propio, indicador=plantines, momento=Medicion.SEGUIMIENTO, fecha=date(2026, 6, 1), valor=80)
        Medicion.objects.create(proyecto=sin_ubicacion, indicador=plantines, momento=Medicion.META, fecha=date(2026, 1, 1), valor=50)
        self.client.force_login(self.tec)
        u, = self.client.get("/visor/api/resumen/").json()["unidades"]
        self.assertEqual((u["id"], u["proyectos"], u["sin_ubicacion"]), (self.riego.id, 3, 1))
        self.assertEqual(u["geometrias"], {"Point": 2, "LineString": 0, "Polygon": 1})
        self.assertEqual(u["tipos"], [{"nombre": "Sin tipo", "cantidad": 2}, {"nombre": "Tanques", "cantidad": 1}])
        self.assertEqual(u["indicadores"], [{"nombre": "Plantines", "valor": 130.0, "unidad": "plantines", "incluye_metas": True}],
                         "seguimiento (80) + meta del que no tiene seguimiento (50), como la ficha técnica")
        u, = self.client.get("/visor/api/resumen/", {"ids": self.propio.id}).json()["unidades"]
        self.assertEqual((u["proyectos"], u["indicadores"][0]["valor"], u["indicadores"][0]["incluye_metas"]), (1, 80.0, False),
                         "solo lo que se ve en pantalla")
        self.assertEqual(self.client.get("/visor/api/resumen/", {"ids": "0"}).json()["unidades"], [])
        self.assertNotIn("detalle", u, "el detalle por proyecto solo se pide para las sumas por municipio")
        u, = self.client.get("/visor/api/resumen/", {"detalle": 1}).json()["unidades"]
        detalle = {d["id"]: d for d in u["detalle"]}
        self.assertEqual(sorted(detalle[self.propio.id]["municipios"]), sorted([self.m1.id, self.m2.id]))
        self.assertEqual(detalle[self.propio.id]["valores"], {"Plantines": [80.0, False]})
        self.assertEqual(detalle[sin_ubicacion.id]["valores"], {"Plantines": [50.0, True]})
        self.client.force_login(self.enc)
        u, = self.client.get("/visor/api/resumen/").json()["unidades"]
        self.assertEqual(u["proyectos"], 2, "respeta el alcance (el encargado no ve el proyecto lejano)")

    def test_solo_completos_en_el_mapa_y_la_leyenda(self):
        """Con completos=1 se dibujan y se suman solo los proyectos con ubicación y datos; la tabla los tiene todos.
        Una unidad sin indicadores (Residuos) no se vacía: le basta la ubicación."""
        from proyectos.models import Indicador, Medicion, TipoElemento
        area = Indicador.objects.create(nombre="Área plantada", unidad_medida="ha")
        Medicion.objects.create(proyecto=self.propio, indicador=area, momento=Medicion.META, fecha=date(2026, 1, 1), valor=10)
        sin_dibujo = self.proyecto(nombre="Plan sin puntos", municipios=[self.m1], gestion=2026)
        Medicion.objects.create(proyecto=sin_dibujo, indicador=area, momento=Medicion.META, fecha=date(2026, 1, 1), valor=1000)
        # self.ajeno: tiene un punto pero ningún dato
        botadero = self.proyecto(unidad=self.residuos, nombre="Botadero", municipios=[self.m1])
        tipo = TipoElemento.objects.create(nombre="Botadero", unidad=self.residuos, tipo_geometria=TipoElemento.PUNTO)
        Geometria.objects.create(proyecto=botadero, tipo_elemento=tipo, geom=Point(0.6, 0.6, srid=4326))
        self.client.force_login(self.usuario("jefa", roles.ADMINISTRADOR))

        dibujados = lambda **p: sorted(f["properties"]["proyecto_id"] for f in self.client.get("/visor/api/geometrias/", p).json()["features"])
        self.assertEqual(dibujados(), sorted([self.propio.id, self.ajeno.id, botadero.id]))
        self.assertEqual(dibujados(completos=1), sorted([self.propio.id, botadero.id]), "sin el punto que no suma nada")

        unidades = {u["id"]: u for u in self.client.get("/visor/api/resumen/", {"completos": 1}).json()["unidades"]}
        riego = unidades[self.riego.id]
        self.assertEqual((riego["proyectos"], riego["incompletos"], riego["indicadores"][0]["valor"]), (1, 2, 10.0),
                         "no suma las 1000 ha del plan sin puntos ni cuenta el punto sin datos")
        self.assertEqual((unidades[self.residuos.id]["proyectos"], unidades[self.residuos.id]["incompletos"]), (1, 0))
        riego = {u["id"]: u for u in self.client.get("/visor/api/resumen/").json()["unidades"]}[self.riego.id]
        self.assertEqual((riego["proyectos"], riego["indicadores"][0]["valor"]), (3, 1010.0), "sin la opción, como antes")

        filas = {f["id"]: f["completo"] for f in self.client.get("/visor/api/proyectos/").json()["filas"]}
        self.assertEqual(len(filas), 4, "la tabla de atributos los tiene todos")
        self.assertEqual(filas, {self.propio.id: True, self.ajeno.id: False, sin_dibujo.id: False, botadero.id: True})

    def test_ficha_del_proyecto(self):
        self.client.force_login(self.enc)
        ficha = self.client.get(f"/visor/api/proyectos/{self.propio.id}/").json()
        self.assertEqual(ficha["codigo"], self.propio.codigo)
        self.assertEqual(self.client.get(f"/visor/api/proyectos/{self.ajeno.id}/").status_code, 404)
        self.client.force_login(Usuario.objects.create_superuser("root", password="clave-de-prueba-123"))
        ficha = self.client.get(f"/visor/api/proyectos/{self.propio.id}/").json()
        self.assertTrue(ficha["puede_editar"], "el botón abre la edición dentro del visor, no /admin")
        self.assertNotIn("url_admin", ficha)
