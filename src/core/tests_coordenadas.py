"""D47: coordenadas en UTM 19S/20S, grados decimales y grados-minutos-segundos, ida y vuelta."""

from django.contrib.gis.geos import Point
from django.test import SimpleTestCase

from core import coordenadas as c


class CoordenadasTests(SimpleTestCase):
    def test_gms_en_varias_escrituras(self):
        for texto in ("17°24'21.1\" S", "17 24 21,1 S", "-17°24'21.1\"", "17º24’21.1” s", "17°24'21.1''S", "17 24 21.1"):
            self.assertAlmostEqual(c.gms(texto, "lat"), -17.405861, places=5, msg=texto)
        self.assertAlmostEqual(c.gms("66°10'45.3\" O", "lon"), -66.179250, places=5)
        self.assertAlmostEqual(c.gms("66°10'45.3\" W", "lon"), -66.179250, places=5)
        self.assertAlmostEqual(c.gms("17°24.35' S", "lat"), -17.405833, places=5)
        for malo, eje in (("17°75'00\" S", "lat"), ("17°24'21\" O", "lat"), ("abc", "lat"), ("95 0 0 S", "lat")):
            with self.assertRaises(c.CoordenadaInvalida, msg=malo):
                c.gms(malo, eje)

    def test_decimal_asume_sur_y_oeste(self):
        self.assertEqual(c.decimal("17,405864", "lat"), -17.405864)
        self.assertEqual(c.decimal("-66.179261", "lon"), -66.179261)
        self.assertEqual(c.decimal("10.5 N", "lat"), 10.5)
        with self.assertRaises(c.CoordenadaInvalida):
            c.decimal("200", "lon")

    def test_ida_y_vuelta(self):
        p = Point(-66.179261, -17.405864, srid=4326)
        f = c.formatos(p)
        self.assertEqual((f["lat_gms"], f["lon_gms"], f["zona"]), ("17°24'21.1\" S", "66°10'45.3\" O", "19S"))
        vuelta = c.desde_utm(f["este"], f["norte"], 19)
        self.assertAlmostEqual(vuelta.x, p.x, places=6)
        self.assertAlmostEqual(vuelta.y, p.y, places=6)
        self.assertAlmostEqual(c.gms(f["lat_gms"], "lat"), p.y, places=4)
        self.assertEqual(c.formatos(Point(-65.5, -17.4, srid=4326))["zona"], "20S", "al este de -66, zona 20")
        self.assertEqual(len(c.columnas_excel(p)), len(c.COLUMNAS_EXCEL))
        self.assertEqual(c.columnas_excel(None), [None] * len(c.COLUMNAS_EXCEL))

    def test_utm_fuera_de_rango(self):
        with self.assertRaises(c.CoordenadaInvalida):
            c.desde_utm("8075302", "797964", 19)   # invertidos
