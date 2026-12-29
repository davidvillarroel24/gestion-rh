"""D43–D45: importación de licencias aprobadas, marcados por revisar con prioridad y mapa de licencias."""

import io
from datetime import date, datetime

from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook

from core import roles
from importador.models import Importacion
from territorio.models import Municipio, Provincia, Region

from . import aprobadas
from .models import AOP, Categoria, ConfiguracionLicencias, Sector, TipoDocumentoAmbiental, Tramite
from .tests import BaseLicencias

ENCABEZADO = ["Tipo de Licencia", "AOP", "Representante legal", "Municipio", "Sector", "Longitud", "Latitud",
              "Tipo de instrumento (trámite)", "Código de Licencia", "Fecha de emisión", "Estado", "Próximo paso",
              "Fuente / respaldo"]


def caja(oeste, sur, este, norte):
    return MultiPolygon(Polygon(((oeste, sur), (este, sur), (este, norte), (oeste, norte), (oeste, sur))), srid=4326)


def utm(lon, lat):
    """(este, norte) en zona 19S del punto, como texto de la planilla."""
    p = Point(lon, lat, srid=4326)
    p.transform(32719)
    return f"{p.x:,.2f} m E".replace(",", "X").replace(".", ",").replace("X", "."), f"{p.y:.2f} mS"


def planilla(filas):
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Expedientes"
    hoja.append(ENCABEZADO)
    for f in filas:
        hoja.append(f)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


class Territorio(BaseLicencias):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        region = Region.objects.create(nombre="Metropolitana")
        cls.cercado = Municipio.objects.create(nombre="Cochabamba", region=region, geom=caja(-66.3, -17.5, -66.1, -17.3),
                                               provincia=Provincia.objects.create(nombre="Cercado", codigo="0301"))
        cls.sacaba = Municipio.objects.create(nombre="Sacaba", region=region, geom=caja(-66.1, -17.5, -65.9, -17.3),
                                              provincia=Provincia.objects.create(nombre="Chapare", codigo="0309"))


class ConversionesTests(Territorio):
    def test_numeros_de_coordenada(self):
        for texto, esperado in [("797.964,20 m E", 797964.2), ("Este 799164.00", 799164.0), ("815416,045 m.E", 815416.045),
                                ("8.075.302,54 mS", 8075302.54), (805000, 805000.0), ("—", None)]:
            self.assertEqual(aprobadas.numero_coordenada(texto), esperado, texto)

    def test_fechas_tipos_y_numeros(self):
        self.assertEqual(aprobadas.fecha_de("Cochabamba, 15 de enero de 2026"), date(2026, 1, 15))
        self.assertEqual(aprobadas.fecha_de(datetime(2026, 3, 2, 10, 0)), date(2026, 3, 2))
        self.assertIsNone(aprobadas.fecha_de("pendiente"))
        self.assertEqual(aprobadas.tipo_licencia("DECLARATORIA DE ADECUACION AMBIENTAL (DAA) (ACTUALIZADA)"),
                         ("DECLARATORIA DE ADECUACION AMBIENTAL (DAA)", True))
        self.assertEqual(aprobadas.tipo_licencia("CERTIFICADO DE DISPENSACIÓN CATEGORÍA III (CD–C3)")[0],
                         "CERTIFICADO DE DISPENSACIÓN CATEGORÍA III (CD)")
        self.assertEqual(aprobadas.numero_de("N° 030101-11/SDMAyRH-PPM-PASA FNCA-3105 CD-001/2026"), ("FNCA", "3105"))
        self.assertEqual(aprobadas.numero_de("MA 0451"), ("MA", "451"))
        self.assertIsNone(aprobadas.numero_de("sin número"))

    def test_ubicar(self):
        territorio = aprobadas.Territorio()
        este, norte = utm(-66.2, -17.4)
        punto, avisos = aprobadas.ubicar(este, norte, self.cercado, territorio)
        self.assertAlmostEqual(punto.x, -66.2, places=5)
        self.assertEqual(avisos, [])
        punto, avisos = aprobadas.ubicar(norte, este, self.cercado, territorio)
        self.assertIsNotNone(punto, "este y norte invertidos se corrigen")
        self.assertEqual(avisos[0][0], aprobadas.BAJA)
        punto, avisos = aprobadas.ubicar(este, norte, self.sacaba, territorio)
        self.assertIsNotNone(punto)
        self.assertEqual(avisos, [(aprobadas.MEDIA, "La coordenada cae en Cochabamba, no en Sacaba")])
        sin_punto = str(round(aprobadas.numero_coordenada(este) * 1000))
        punto, avisos = aprobadas.ubicar(sin_punto, norte, self.cercado, territorio)
        self.assertAlmostEqual(punto.x, -66.2, places=4)
        self.assertIn("faltaba el punto decimal", avisos[0][1])
        self.assertEqual(aprobadas.ubicar(este, este, self.cercado, territorio)[0], None)
        self.assertEqual(aprobadas.ubicar(None, None, self.cercado, territorio), (None, [(aprobadas.BAJA, "Sin coordenadas en la planilla")]))


class ImportacionTests(Territorio):
    def setUp(self):
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.torre = AOP.objects.create(nombre="Edificio Torre Sol")
        self.palmas = AOP.objects.create(nombre="Condominio Las Palmas")
        self.t_torre = Tramite.objects.create(aop=self.torre, numero_asignado="FNCA 3105", fecha_presentacion=date(2025, 12, 1))
        self.t_palmas = Tramite.objects.create(aop=self.palmas, numero_asignado="FNCA-200", fecha_presentacion=date(2025, 11, 5))
        en_cercado, en_sacaba = utm(-66.2, -17.4), utm(-66.0, -17.4)
        self.archivo = planilla([
            ["CERTIFICADO DE DISPENSACIÓN CATEGORIA III (CD)", "EDIFICIO TORRE SOL", "Juan Pérez", "Cochabamba",
             "Urbanismo y vivienda", *en_cercado, "IRAP", "N° 030101-11/SDMAyRH-PPM-PASA FNCA-3105 CD-001/2026",
             "15 de enero de 2026", "CONCLUIDO", "IMA", "CARPETA DEL IRAP"],
            ["DECLARATORIA DE ADECUACION AMBIENTAL (DAA)", "CONDOMINIO LAS PALMAS II", "", "Cochabamba",
             "Urbanismo y vivienda", *en_sacaba, "IRAP", "N° 0301-SDMAyRH FNCA-200 DAA-002/2026", datetime(2026, 1, 20),
             "CONCLUIDO", "-", "CARPETA DEL IRAP"],
            ["DECLARATORIA DE ADECUACION AMBIENTAL (DAA) (ACTUALIZADA)", "Planta de hormigón Nueva", "Ana Rocha", "Sacaba",
             "Industria", None, None, "ACTUALIZACION DEL IRAP", "N° 0301-SDMAyRH MA-0999 DAA-003/2026", "3 de febrero de 2026",
             "CONCLUIDO", "-", "CARPETA DEL IRAP"],
            ["DECLARATORIA DE ADECUACION AMBIENTAL (DAA)", "Planta de hormigón Nueva", "", "Sacaba", "", None, None, "IRAP",
             "N° 0301-SDMAyRH MA-0999 DAA-003/2026", "", "CONCLUIDO", "-", ""],
        ])

    def subir(self):
        self.client.force_login(self.admin)
        r = self.client.post("/licencias/importar/", {"tipo": "aprobadas",
                                                      "archivo": SimpleUploadedFile("aprobadas.xlsx", self.archivo)})
        imp = Importacion.objects.get(destino="licencias:aprobadas")
        self.assertRedirects(r, f"/licencias/importar/{imp.pk}/aprobadas/")
        return imp

    def test_revisar_importar_y_revertir(self):
        imp = self.subir()
        r = self.client.get(f"/licencias/importar/{imp.pk}/aprobadas/")
        self.assertEqual(r.context["resumen"]["aop_nuevas"], 1)
        self.assertEqual(r.context["resumen"]["repetidas"], 1)
        self.assertEqual(r.context["resumen"]["revisar"], {"alta": 1, "media": 1, "baja": 0})
        self.assertFalse(Tramite.objects.exclude(codigo_licencia="").exists(), "la revisión no guarda nada")
        self.assertEqual(self.client.get(f"/licencias/importar/{imp.pk}/aprobadas/?excel=1").status_code, 200)

        self.client.post(f"/licencias/importar/{imp.pk}/aprobadas/", {"accion": "importar"})
        imp.refresh_from_db()
        self.assertEqual(imp.estado, Importacion.APLICADA)
        self.t_torre.refresh_from_db()
        self.assertEqual(self.t_torre.codigo_licencia, "N° 030101-11/SDMAyRH-PPM-PASA FNCA-3105 CD-001/2026")
        self.assertEqual(self.t_torre.fecha_resultado, date(2026, 1, 15))
        self.assertTrue(self.t_torre.categoria.es_final)
        self.assertEqual(self.t_torre.revisar_prioridad, "")
        self.torre.refresh_from_db()
        self.assertAlmostEqual(self.torre.ubicacion.x, -66.2, places=5)
        self.assertEqual(self.torre.sector.nombre, "Urbanismo y vivienda")
        self.assertEqual(list(self.torre.municipios.all()), [self.cercado])
        self.assertEqual(self.torre.representante.nombre, "Juan Pérez")
        self.t_palmas.refresh_from_db()
        self.assertEqual(self.t_palmas.revisar_prioridad, "media")
        self.assertIn("cae en Sacaba", self.t_palmas.revisar_motivo)
        nueva = Tramite.objects.get(aop__nombre="Planta de hormigón Nueva")
        self.assertEqual((nueva.revisar_prioridad, nueva.numero_asignado), ("alta", "MA-999"))
        self.assertEqual(nueva.tipo_ingreso.nombre, "Actualización")
        self.assertEqual(Categoria.objects.filter(tramites__isnull=False).distinct().count(), 2)

        r = self.client.post(f"/licencias/importar/{imp.pk}/revertir/", {"motivo": "Prueba"})
        imp.refresh_from_db()
        self.assertEqual(imp.estado, Importacion.REVERTIDA)
        self.t_torre.refresh_from_db()
        self.torre.refresh_from_db()
        self.assertEqual((self.t_torre.codigo_licencia, self.torre.ubicacion, self.torre.sector), ("", None, None))
        self.assertFalse(self.torre.municipios.exists())
        self.assertFalse(AOP.objects.filter(nombre="Planta de hormigón Nueva").exists())
        self.assertFalse(Sector.objects.exists())

    def test_descartar(self):
        imp = self.subir()
        self.client.post(f"/licencias/importar/{imp.pk}/aprobadas/", {"accion": "descartar"})
        self.assertFalse(Importacion.objects.filter(pk=imp.pk).exists())

    def test_planilla_sin_columnas(self):
        self.client.force_login(self.admin)
        libro = Workbook()
        libro.active.append(["Nombre", "Otra"])
        salida = io.BytesIO()
        libro.save(salida)
        self.client.post("/licencias/importar/", {"tipo": "aprobadas", "archivo": SimpleUploadedFile("x.xlsx", salida.getvalue())})
        imp = Importacion.objects.get(destino="licencias:aprobadas")
        r = self.client.get(f"/licencias/importar/{imp.pk}/aprobadas/", follow=True)
        self.assertContains(r, "Faltan columnas")
        self.assertFalse(Importacion.objects.filter(pk=imp.pk).exists())

    def test_solo_el_administrador(self):
        self.client.force_login(self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS))
        self.assertEqual(self.client.post("/licencias/importar/", {"tipo": "aprobadas"}).status_code, 403)


class MarcadosTests(BaseLicencias):
    def setUp(self):
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        aop = AOP.objects.create(nombre="Planta Norte")
        self.t = Tramite.objects.create(aop=aop, revisar_prioridad="alta", revisar_motivo="AOP nueva")
        Tramite.objects.create(aop=aop, revisar_prioridad="baja", revisar_motivo="Sin coordenadas")

    def test_lista_filtra_y_marca_revisado(self):
        self.client.force_login(self.admin)
        r = self.client.get("/licencias/revision/?seccion=marcados&prioridad=alta")
        self.assertEqual(len(r.context["marcados"]), 1)
        self.assertContains(r, "AOP nueva")
        self.assertContains(self.client.get(f"/licencias/{self.t.pk}/"), "Por revisar: Alta")
        self.assertContains(self.client.get("/licencias/alertas/?seccion=revisar"), "<strong>2</strong>")
        self.client.post("/licencias/revision/", {"seccion": "marcados", "accion": "revisado", "tramite": self.t.pk,
                                                  "nota": "es la misma AOP"})
        self.t.refresh_from_db()
        self.assertEqual((self.t.revisar_prioridad, self.t.revisar_motivo), ("", ""))
        self.assertEqual(self.t.history.first().history_change_reason, "Revisado: es la misma AOP")
        self.assertEqual(self.t.history.first().history_user, self.admin)


class MapaTests(Territorio):
    def setUp(self):
        cat = Categoria.objects.create(nombre="DECLARATORIA DE ADECUACION AMBIENTAL (DAA)", es_final=True)
        self.aop = AOP.objects.create(nombre="Edificio Mirador", ubicacion=Point(-66.2, -17.4, srid=4326),
                                      sector=Sector.objects.create(nombre="Urbanismo"))
        self.aop.municipios.add(self.cercado)
        Tramite.objects.create(aop=self.aop, categoria=cat, codigo_licencia="DAA-1/2026", fecha_resultado=date(2026, 1, 5))
        AOP.objects.create(nombre="Sin ubicación")
        self.funcionario = self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS)
        config = ConfiguracionLicencias.actual()
        config.columnas_funcionario = ["numero", "aop", "fecha_presentacion"]
        config.save()

    def test_los_tres_roles_ven_el_mapa(self):
        for usuario in (self.usuario("jefe-lic", roles.ADMIN_LICENCIAS), self.usuario("dir", roles.DIRECTOR_LICENCIAS),
                        self.funcionario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get("/licencias/mapa/").status_code, 200, usuario)
        self.client.force_login(self.usuario("otro"))
        self.assertEqual(self.client.get("/licencias/mapa/datos/").status_code, 403)

    def test_datos_y_filtros(self):
        self.client.force_login(self.usuario("dir", roles.DIRECTOR_LICENCIAS))
        datos = self.client.get("/licencias/mapa/datos/").json()
        self.assertEqual(len(datos["features"]), 1)
        p = datos["features"][0]["properties"]
        self.assertEqual((p["categoria"], p["codigo"], p["sector"], p["municipio"]),
                         ("DECLARATORIA DE ADECUACION AMBIENTAL (DAA)", "DAA-1/2026", "Urbanismo", "Cochabamba"))
        self.assertEqual(len(self.client.get("/licencias/mapa/datos/?anio=2025").json()["features"]), 0)
        self.assertEqual(len(self.client.get(f"/licencias/mapa/datos/?municipio={self.sacaba.pk}").json()["features"]), 0)
        self.assertEqual(len(self.client.get("/licencias/mapa/datos/?q=mirador").json()["features"]), 1)
        self.assertEqual(self.client.get("/licencias/mapa/datos/?excel=1").status_code, 200)

    def test_funcionario_solo_ve_sus_columnas(self):
        self.client.force_login(self.funcionario)
        p = self.client.get("/licencias/mapa/datos/").json()["features"][0]["properties"]
        self.assertNotIn("categoria", p)
        self.assertNotIn("codigo", p)
        self.assertEqual(p["aop"], "Edificio Mirador")

    def test_ubicar_la_aop_desde_su_ficha(self):
        otra = AOP.objects.create(nombre="Galpón Sur")
        otra.municipios.add(self.sacaba)
        self.client.force_login(self.funcionario)
        este, norte = utm(-66.0, -17.45)
        self.client.post(f"/licencias/aop/{otra.pk}/", {"accion": "ubicacion", "este": este, "norte": norte})
        otra.refresh_from_db()
        self.assertAlmostEqual(otra.ubicacion.y, -17.45, places=5)
        r = self.client.post(f"/licencias/aop/{otra.pk}/", {"accion": "ubicacion", "latitud": "-10", "longitud": "-60"})
        self.assertContains(r, "fuera del departamento")
        self.client.post(f"/licencias/aop/{otra.pk}/", {"accion": "ubicacion", "latitud": "-17.35", "longitud": "-66.25"})
        otra.refresh_from_db()
        self.assertAlmostEqual(otra.ubicacion.x, -66.25)
        self.client.force_login(self.usuario("dir", roles.DIRECTOR_LICENCIAS))
        self.client.post(f"/licencias/aop/{otra.pk}/", {"accion": "ubicacion", "quitar": "on"})
        otra.refresh_from_db()
        self.assertIsNotNone(otra.ubicacion, "el Director no edita")
