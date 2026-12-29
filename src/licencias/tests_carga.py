"""Etapa 11.4: fila «Pegar desde Excel» sobre la tabla e importación de planillas (administrador)."""

import io
import json
from datetime import date, datetime

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from core import roles
from core.models import Persona
from core.tests import cuadrado
from importador.models import Importacion
from territorio.models import Municipio, Provincia, Region

from . import carga
from .models import AOP, Categoria, TipoDocumentoAmbiental, Tramite
from .tests import BaseLicencias

# Fila 3 de la hoja del CD (PLANTILLA A:L), tal como la copia el funcionario.
FILA_CD = {
    "id_planilla": "1", "municipios": "CERCADO", "numero_asignado": "Nº 030101-13/DRNMA-MA-1801 DAA-32/2020",
    "fecha_presentacion": "06/04/2026", "mes": "4", "anio": "2026", "aop": 'EDIFICIO "MONZA" MULTIFAMILIAR - COMERCIAL',
    "tipo_documento": "INFORME DE MONITOREO AMBIENTAL", "representante": "MARIA LOPEZ\nCARLOS ROJAS",
    "consultor": "LIZETTE ALVAREZ", "telefono": "65350537", "correo": "JulyOA@hotmail.com",
}


class ValoresTests(BaseLicencias):
    def test_fechas(self):
        hoy = date(2026, 12, 2)
        self.assertEqual(carga.fecha_de("06/04/2026", 4, hoy), (date(2026, 4, 6), None))
        self.assertEqual(carga.fecha_de("4/6/2026", 4, hoy)[0], date(2026, 4, 6), "mes/día de la app anterior, por el mes")
        f, aviso = carga.fecha_de("11/12/2026", None, date(2026, 11, 20))
        self.assertEqual(f, date(2026, 11, 12))
        self.assertIn("mes/día", aviso, "al revés quedaría en el futuro")
        self.assertEqual(carga.fecha_de(46118, None, hoy)[0], date(2026, 4, 6), "número de serie de Excel")
        self.assertEqual(carga.fecha_de("2026-04-06", None, hoy)[0], date(2026, 4, 6))
        self.assertEqual(carga.fecha_de(datetime(2026, 5, 1), 1, hoy)[0], date(2026, 1, 5), "invertida por Google Sheets")
        with self.assertRaises(ValueError):
            carga.fecha_de("ayer", None, hoy)

    def test_recepcion(self):
        self.assertEqual(carga._recepcion("SI-REC.23/02/2026-012000"), (True, date(2026, 2, 23), "012000"))
        self.assertEqual(carga._recepcion("si"), (True, None, ""))
        self.assertIsNone(carga._recepcion("entregado a don Pedro"))
        self.assertEqual(carga._recepcion("SIREC.24/07/2026-1029"), (True, date(2026, 7, 24), "1029"))
        self.assertEqual(carga._recepcion("REC.REC.27/04/2026-474"), (True, date(2026, 4, 27), "474"))
        self.assertEqual(carga._recepcion("NO"), (False, None, ""))

    def test_en_lote_una_fecha_de_resultado_imposible_no_descarta_la_fila(self):
        ctx = carga.Contexto()
        crudo = {"aop": "HOTEL", "fecha_presentacion": "03/03/2025", "fecha_resultado": "30/02/2025"}
        self.assertIn("fecha_resultado", carga.convertir_fila(1, crudo, "tramites", ctx).errores, "al pegar, en rojo")
        f = carga.convertir_fila(1, crudo, "tramites", ctx, lote=True)
        self.assertEqual(f.errores, {})
        self.assertIn("fecha_resultado", f.avisos)
        self.assertNotIn("fecha_resultado", f.datos)
        crudo = {"aop": "HOTEL", "fecha_presentacion": "05/09/2923"}
        self.assertIn("es imposible", carga.convertir_fila(1, crudo, "tramites", ctx).errores["fecha_presentacion"])
        f = carga.convertir_fila(1, crudo, "tramites", ctx, lote=True)
        self.assertEqual((f.errores, f.datos.get("fecha_presentacion")), ({}, None))

    def test_en_lote_se_reubican_valores_de_columnas_que_cambiaron_de_uso(self):
        ctx = carga.Contexto()
        # Consulta_Categoria 2025: el resultado está en «Estado_Doc» (que el preset lleva a la fecha del resultado).
        f = carga.convertir_fila(1, {"aop": "X", "fecha_resultado": "OBS.", "categoria": "REINGRESO"}, "consultas", ctx, lote=True)
        self.assertEqual(f.datos["tipo_ingreso"].nombre, "Reingreso")
        self.assertEqual(f.original["categoria"], "OBS.", "el resultado queda como texto para el revisor")
        self.assertEqual(f.crudo["fecha_resultado"], "OBS.", "el texto original conserva su columna")
        # Una fecha en «Entrega» (tipo de ingreso) es la fecha del resultado.
        f = carga.convertir_fila(1, {"aop": "X", "tipo_ingreso": "13/03/2020"}, "tramites", ctx, lote=True)
        self.assertEqual(f.datos["fecha_resultado"], date(2020, 3, 13))

    def test_encabezados(self):
        self.assertEqual(carga.mapear_encabezados(["ID", "MUNICIPIO", "NOMBRE AOP", "TIPO DE DOC.", "Otra cosa"]),
                         ["id_planilla", "municipios", "aop", "tipo_documento", "ignorar"])
        irap = ["ID", "Numero", "Nombre_AOP", "Entrega", "Estado_Doc", "Elab_Not_Lic", "Firma", "Tecnico_1"]
        self.assertEqual(carga.detectar_planilla(irap), "irap")
        self.assertEqual(carga.mapear_encabezados(irap, "irap"),
                         ["ignorar", "numero", "aop", "tipo_ingreso", "categoria", "fecha_resultado", "recepcion", "tecnico"])


class BaseCarga(BaseLicencias):
    def setUp(self):
        region = Region.objects.create(nombre="Metropolitana")
        self.cochabamba = Municipio.objects.create(
            nombre="Cochabamba", codigo_ine="030101", region=region, geom=cuadrado(0),
            provincia=Provincia.objects.create(nombre="Cercado", codigo="0301"))
        self.sacaba = Municipio.objects.create(
            nombre="Sacaba", codigo_ine="030901", region=region, geom=cuadrado(2),
            provincia=Provincia.objects.create(nombre="Chapare", codigo="0309"))
        self.colomi = Municipio.objects.create(
            nombre="Colomi", codigo_ine="030902", region=region, geom=cuadrado(4), provincia=self.sacaba.provincia)
        self.ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        self.cnca = TipoDocumentoAmbiental.objects.get(sigla="CNCA")
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.funcionario = self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS)


class PegarTests(BaseCarga):
    def enviar(self, accion, filas, destino="tramites", aops=None):
        return self.client.post(f"/licencias/pegar/{accion}/", json.dumps({"destino": destino, "filas": filas, "aops": aops or {}}),
                                content_type="application/json")

    def test_la_fila_esta_sobre_la_tabla(self):
        self.client.force_login(self.funcionario)
        r = self.client.get("/licencias/")
        self.assertContains(r, 'id="grilla-pegar"')
        self.assertContains(r, "licencias/pegar.")  # con manifest el nombre lleva hash: pegar.<hash>.js
        self.assertNotContains(r, 'href="/licencias/importar/"', msg_prefix="importar es solo del administrador")
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/licencias/"), 'href="/licencias/importar/"')

    def test_revisar_la_fila_del_cd(self):
        self.client.force_login(self.funcionario)
        r = self.enviar("revisar", [FILA_CD]).json()
        fila = r["filas"][0]
        self.assertEqual(fila["errores"], {})
        self.assertEqual(fila["avisos"], {}, "«CERCADO» es Cochabamba y el tipo se reconoce por el nombre")
        self.assertEqual(r["siguiente"], 1)
        self.assertEqual(Tramite.objects.count(), 0, "revisar no guarda")

    def test_guardar_crea_tramite_aop_y_personas(self):
        self.client.force_login(self.funcionario)
        r = self.enviar("guardar", [FILA_CD])
        self.assertEqual(r.status_code, 200, r.content)
        t = Tramite.objects.get()
        self.assertEqual(t.numero, "1", "el N.º de folder lo propone el sistema")
        self.assertEqual(t.fecha_presentacion, date(2026, 4, 6))
        self.assertEqual(t.tipo_documento, self.ima)
        self.assertEqual(list(t.aop.municipios.all()), [self.cochabamba])
        self.assertEqual(t.aop.representante.nombre, "MARIA LOPEZ / CARLOS ROJAS")
        self.assertEqual(t.aop.representante.correo, "julyoa@hotmail.com")
        self.assertEqual(t.aop.consultor.telefono, "65350537")
        self.assertEqual(t.registrado_por, self.funcionario)
        self.assertEqual(t.texto_original["municipios"], "CERCADO", "la fila queda tal como llegó")
        imp = Importacion.objects.get()
        self.assertEqual((imp.destino, imp.opciones["origen"], imp.estado), ("licencias:tramites", "pegado", Importacion.APLICADA))
        # La siguiente fila toma el número que sigue.
        self.enviar("guardar", [{**FILA_CD, "fecha_presentacion": "07/04/2026"}])
        self.assertEqual(Tramite.objects.order_by("-id").first().numero, "2")
        self.assertEqual(AOP.objects.count(), 1, "reingreso: la misma AOP")
        self.assertEqual(Persona.objects.count(), 2)

    def test_el_numero_de_folder_vuelve_a_1_cada_anio(self):
        aop = AOP.objects.create(nombre="ANTIGUA")
        Tramite.objects.create(aop=aop, numero="4900", fecha_presentacion=date(2017, 5, 2))
        self.assertEqual(carga.siguiente_numero("tramites"), 1)
        Tramite.objects.create(aop=aop, numero="12", fecha_presentacion=date.today())
        self.assertEqual(carga.siguiente_numero("tramites"), 13)
        # Ingreso de diciembre del año anterior con la fecha mal escrita: sigue la numeración de su año.
        Tramite.objects.create(aop=aop, numero="2911", fecha_presentacion=date.today(),
                               texto_original={"anio": str(date.today().year - 1)})
        self.assertEqual(carga.siguiente_numero("tramites"), 13)

    def test_errores_y_avisos(self):
        self.client.force_login(self.funcionario)
        fila = {**FILA_CD, "aop": "", "municipios": "Sacabba", "tipo_documento": "Informe raro", "fecha_presentacion": "31/02/2026"}
        r = self.enviar("revisar", [fila]).json()["filas"][0]
        self.assertIn("aop", r["errores"])
        self.assertIn("fecha_presentacion", r["errores"])
        self.assertIn("municipios", r["avisos"])
        self.assertEqual(r["sugerencias"]["municipios"][0], "Sacaba")
        self.assertIn("tipo_documento", r["avisos"])
        self.assertEqual(self.enviar("guardar", [fila]).status_code, 400)
        self.assertEqual(Tramite.objects.count(), 0)
        r = self.enviar("revisar", [{**FILA_CD, "municipios": "Cbba"}]).json()["filas"][0]
        self.assertEqual(r["sugerencias"]["municipios"][0], "Cochabamba", "abreviatura")

    def test_valor_fuera_de_la_lista_se_guarda_con_su_texto(self):
        self.client.force_login(self.funcionario)
        self.enviar("guardar", [{**FILA_CD, "tipo_documento": "Informe raro"}])
        t = Tramite.objects.get()
        self.assertIsNone(t.tipo_documento)
        self.assertEqual(t.texto_original["tipo_documento"], "Informe raro")

    def test_aop_parecida_pide_elegir(self):
        self.client.force_login(self.funcionario)
        self.enviar("guardar", [FILA_CD])
        aop = AOP.objects.get()
        parecida = {**FILA_CD, "aop": "EDIFICIO MONSA MULTIFAMILIAR COMERCIAL", "fecha_presentacion": "08/04/2026"}
        r = self.enviar("guardar", [parecida])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["filas"][0]["parecidas"][0]["id"], aop.pk)
        self.assertEqual(self.enviar("guardar", [parecida], aops={"0": aop.pk}).status_code, 200)
        self.assertEqual(AOP.objects.count(), 1, "eligió la existente")
        self.assertEqual(self.enviar("guardar", [{**parecida, "fecha_presentacion": "09/04/2026"}], aops={"0": 0}).status_code, 200)
        self.assertEqual(AOP.objects.count(), 2, "confirmó que es nueva")

    def test_consulta_de_categoria(self):
        self.client.force_login(self.funcionario)
        r = self.enviar("guardar", [{**FILA_CD, "tipo_documento": "CONSULTA"}], destino="consultas")
        self.assertEqual(r.status_code, 200, r.content)
        t = Tramite.objects.get()
        self.assertEqual(t.tipo_documento, self.cnca, "en consultas el tipo es siempre CNCA")
        self.assertEqual(t.numero, "1", "cada pestaña lleva su numeración")

    def test_sin_permiso(self):
        self.client.force_login(self.usuario("jefa", roles.ADMINISTRADOR))
        self.assertEqual(self.enviar("revisar", [FILA_CD]).status_code, 403)


def planilla(hojas):
    """Excel en memoria: {nombre: [filas]}."""
    libro = Workbook()
    libro.remove(libro.active)
    for nombre, filas in hojas.items():
        hoja = libro.create_sheet(nombre)
        for fila in filas:
            hoja.append(fila)
    salida = io.BytesIO()
    libro.save(salida)
    return SimpleUploadedFile("RECEPCION.xlsx", salida.getvalue())


IRAP = [
    ["ID", "Numero", "Municipio", "Numero_Asignado", "Primera_Fecha_Presentacion", "Mes_Ingreso", "Año_Ingreso", "Nombre_AOP",
     "Tipo_Documento", "Representante_Legal", "Nombre_Cosultor", "Telefono", "Tecnico_1", "Entrada", "Salida", "Legal",
     "Recepcion", "Entrega", "Estado_Doc", "Elab_Not_Lic", "Firma", "Observaciones", "Registrado_Por", "Eliminado"],
    [1, 112, "COLOMI", "MA-3364", "1/22/2026", 1, 2025, "EDIFICIO SAN AGUSTIN", "MA", "SANDRA DAVALOS SILES",
     "ROGER AYALA VILLEGAS", 70772164, "GONZALES", None, None, "AREVALO", None, "REINGRESO", "CAT 4",
     datetime(2026, 2, 4), "SI-REC.23/02/2026-012000", None, None, False],
    [2, 113, "COCHABAMBA", "IMA 2024-2025", "1/22/2026", 1, 2026, 'ESTACION DE SERVICIO "INDEPENDENCIA"', "IMA",
     "DEYSI CLAROS BLANCO", "ING. TEDDY PEREZ", 70714193, "SALAZAR", None, None, None, None, "INICIO", "IMA",
     datetime(2026, 4, 16), "SI", None, None, None],
    [3, 114, "SACABA", None, "31/02/2026", 2, 2026, None, "IMA", None, None, None, None, None, None, None, None, None, None,
     datetime(2026, 4, 16), None, None, None, None],
]
CONSULTAS = [
    ["ID", "Numero", "Municipio", "Primera_Fecha_Presentacion", "Nombre_AOP", "Tipo_Documento", "Representante_Legal",
     "Tecnico_1", "Entrada", "Salida", "Entrega", "Estado_Doc", "Recepcion", "Firma", "Registrado_Por", "Eliminado"],
    [1, 1, "CERCADO", datetime(2026, 5, 1), "SHIELD FUMIGACIONES", "CNCA", "JUAN CARLOS BUENDIA SOTO", "CESPEDES", None, None,
     "CAT 4", datetime(2026, 1, 16), "SI", None, None, None],
]


class ImportarTests(BaseCarga):
    def setUp(self):
        super().setUp()
        self.cat4 = Categoria.objects.create(nombre="CAT 4", dias=10)
        self.client.force_login(self.admin)

    def subir(self, **hojas):
        r = self.client.post("/licencias/importar/", {"archivo": planilla(hojas)})
        imp = Importacion.objects.get(destino="licencias:planilla", estado=Importacion.PENDIENTE)
        self.assertRedirects(r, f"/licencias/importar/{imp.pk}/", fetch_redirect_response=False)
        return imp

    def test_solo_el_administrador(self):
        self.client.force_login(self.funcionario)
        for url in ("/licencias/importar/", "/licencias/descargar-todo/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_login(self.usuario("root", superusuario=True))
        self.assertEqual(self.client.get("/licencias/importar/").status_code, 200)

    def test_planilla_irap_de_la_app_anterior(self):
        imp = self.subir(IRAP=IRAP)
        r = self.client.get(f"/licencias/importar/{imp.pk}/")
        self.assertContains(r, "Planilla de la app anterior (IRAP)")
        self.assertEqual(r.context["validas"], 2)
        self.assertEqual(r.context["n_errores"], 1, "la fila sin AOP no pasa")
        r = self.client.post(f"/licencias/importar/{imp.pk}/", {"mapeo": r.context["imp"].opciones["mapeo"],
                                                               "destino": "tramites", "omitir_duplicados": "on", "importar": "1"})
        self.assertRedirects(r, "/licencias/importar/", fetch_redirect_response=False)
        t = Tramite.objects.get(numero="112")
        self.assertEqual(t.fecha_presentacion, date(2026, 1, 22), "mes/día de la app anterior")
        self.assertEqual(t.tipo_ingreso.nombre, "Reingreso", "«Entrega» es el tipo de ingreso")
        self.assertEqual(t.categoria, self.cat4, "«Estado_Doc» es el resultado")
        self.assertEqual(t.fecha_resultado, date(2026, 2, 4))
        self.assertEqual((t.entregado, t.fecha_recepcion, t.nro_recepcion), (True, date(2026, 2, 23), "012000"))
        self.assertEqual((t.tecnico, t.legal), ("GONZALES", "AREVALO"))
        self.assertEqual(list(t.aop.municipios.all()), [self.colomi])
        otro = Tramite.objects.get(numero="113")
        self.assertEqual(otro.gestion_documento, "2024-2025", "sale del número asignado «IMA 2024-2025»")
        self.assertIsNone(otro.categoria)
        self.assertEqual(otro.texto_original["categoria"], "IMA", "lo que no coincide queda para el revisor")

        # Otra vez el mismo archivo: no duplica.
        imp2 = self.subir(IRAP=IRAP)
        self.assertEqual(self.client.get(f"/licencias/importar/{imp2.pk}/").context["duplicadas"], 2)

    def test_consultas_y_fecha_invertida(self):
        imp = self.subir(IRAP=IRAP, Consulta_Categoria=CONSULTAS)
        r = self.client.post(f"/licencias/importar/{imp.pk}/", {"hoja": "Consulta_Categoria"}, follow=True)
        self.assertEqual(r.context["destino"], "consultas")
        self.assertEqual(r.context["validas"], 1)
        self.client.post(f"/licencias/importar/{imp.pk}/", {"mapeo": r.context["imp"].opciones["mapeo"], "destino": "consultas",
                                                           "omitir_duplicados": "on", "importar": "1"})
        t = Tramite.objects.get()
        self.assertEqual(t.tipo_documento, self.cnca)
        self.assertEqual(t.categoria, self.cat4, "en Consulta_Categoria «Entrega» es el resultado")
        self.assertEqual(t.fecha_resultado, date(2026, 1, 16), "«Estado_Doc» es la fecha")
        self.assertEqual(t.fecha_presentacion, date(2026, 1, 5), "01/05 era 5 de enero: no puede ser posterior al resultado")
        self.assertEqual(list(t.aop.municipios.all()), [self.cochabamba])

    def test_mapeo_editable_y_revertir(self):
        imp = self.subir(Hoja=[["NOMBRE AOP", "MUNICIPIO", "FECHA", "COSA"], ["HOTEL TUNARI", "Sacaba", "03/03/2026", "Colomi"]])
        r = self.client.get(f"/licencias/importar/{imp.pk}/")
        self.assertEqual(r.context["imp"].opciones["mapeo"], ["aop", "municipios", "fecha_presentacion", "ignorar"])
        # El usuario cambia «COSA» a municipios y descarta la columna original de municipio.
        self.client.post(f"/licencias/importar/{imp.pk}/", {"mapeo": ["aop", "ignorar", "fecha_presentacion", "municipios"],
                                                           "destino": "tramites", "importar": "1"})
        t = Tramite.objects.get()
        self.assertEqual(list(t.aop.municipios.all()), [self.colomi])
        imp.refresh_from_db()
        self.assertEqual(imp.estado, Importacion.APLICADA)
        r = self.client.post(f"/licencias/importar/{imp.pk}/revertir/", {"motivo": "Prueba"}, follow=True)
        self.assertContains(r, "revertida")
        self.assertFalse(Tramite.objects.exists())
        self.assertFalse(AOP.objects.exists(), "la AOP nueva también se quita")

    def test_revertir_reingreso_quita_el_municipio_agregado(self):
        aop = AOP.objects.create(nombre="HOTEL TUNARI")
        aop.municipios.add(self.sacaba)
        imp = self.subir(Hoja=[["NOMBRE AOP", "MUNICIPIO", "FECHA"], ["Hotel Tunari", "Colomi", "03/03/2026"]])
        self.client.post(f"/licencias/importar/{imp.pk}/", {"mapeo": ["aop", "municipios", "fecha_presentacion"],
                                                           "destino": "tramites", "importar": "1"})
        self.assertEqual(set(aop.municipios.all()), {self.sacaba, self.colomi})
        self.client.post(f"/licencias/importar/{imp.pk}/revertir/", {"motivo": "Prueba"})
        self.assertEqual(list(aop.municipios.all()), [self.sacaba])
        self.assertTrue(AOP.objects.filter(pk=aop.pk).exists())

    def test_descargar_todo_se_puede_volver_a_importar(self):
        self.client.force_login(self.funcionario)
        self.client.post("/licencias/pegar/guardar/", json.dumps({"destino": "tramites", "filas": [FILA_CD]}),
                         content_type="application/json")
        self.client.force_login(self.admin)
        r = self.client.get("/licencias/descargar-todo/")
        libro = load_workbook(io.BytesIO(r.content))
        self.assertEqual(libro.sheetnames, ["Trámites (IRAP)", "Consultas de categoría"])
        encabezados = [c.value for c in libro.worksheets[0][1]]
        mapeo = dict(zip(encabezados, carga.mapear_encabezados(encabezados)))
        self.assertEqual((mapeo["AOP"], mapeo["Número"], mapeo["Correo del representante"], mapeo["Vence"]),
                         ("aop", "numero", "correo", "ignorar"))
        self.assertEqual(libro.worksheets[0].max_row, 2)
        # Reimportado, todo es duplicado.
        r = self.client.post("/licencias/importar/", {"archivo": SimpleUploadedFile("todo.xlsx", r.content)}, follow=True)
        self.assertEqual(r.context["duplicadas"], 1)
        self.assertEqual(r.context["validas"], 0)


class ImportarVariasVecesTests(BaseCarga):
    """El mismo archivo otra vez no duplica; las cargas grandes siguen en segundo plano y van de a una."""

    def setUp(self):
        super().setUp()
        self.cat4 = Categoria.objects.create(nombre="CAT 4", dias=10)
        self.client.force_login(self.admin)

    subir = ImportarTests.subir

    def importar(self, imp, destino="tramites", **extra):
        r = self.client.get(f"/licencias/importar/{imp.pk}/")
        return self.client.post(f"/licencias/importar/{imp.pk}/", {
            "mapeo": r.context["imp"].opciones["mapeo"], "destino": destino, "omitir_duplicados": "on", "importar": "1", **extra})

    def test_reimportar_omite_tambien_las_filas_sin_fecha(self):
        sin_fecha = [5, 115, "SACABA", None, None, 3, 2026, "TALLER SIN FECHA", "IMA", None, None, None, None, None, None,
                     None, None, None, None, None, None, None, None, None]
        self.importar(self.subir(IRAP=IRAP + [sin_fecha]))
        self.assertEqual(Tramite.objects.count(), 3)
        imp = self.subir(IRAP=IRAP + [sin_fecha, [6, 116, "SACABA", None, "02/03/2026", 3, 2026, "NUEVA", "IMA"] + [None] * 15])
        r = self.client.get(f"/licencias/importar/{imp.pk}/")
        self.assertEqual((r.context["duplicadas"], r.context["validas"]), (3, 1), "la de sin fecha se reconoce por su N.º y año")
        self.importar(imp)
        self.assertEqual(Tramite.objects.count(), 4)
        self.assertContains(self.client.get(f"/licencias/importar/{imp.pk}/"), "3 filas omitidas porque ya existían")

    def test_carga_grande_en_segundo_plano(self):
        from unittest import mock

        from django.test import override_settings

        from . import importacion
        imp = self.subir(IRAP=IRAP)
        pendientes = []
        with override_settings(LICENCIAS_SEGUNDO_PLANO_DESDE=1), mock.patch.object(importacion, "lanzar", pendientes.append):
            r = self.importar(imp)
            self.assertRedirects(r, f"/licencias/importar/{imp.pk}/", fetch_redirect_response=False)
            r = self.client.get(f"/licencias/importar/{imp.pk}/")
            self.assertContains(r, "Importando 2 filas")
            self.assertContains(r, 'http-equiv="refresh"')
            self.assertContains(self.client.get("/licencias/importar/"), "Importando…")
            # Mientras tanto no se puede empezar otra.
            self.client.post("/licencias/importar/", {"archivo": planilla({"Hoja": [["NOMBRE AOP", "FECHA"], ["OTRA AOP", "03/03/2026"]]})})
            otra = Importacion.objects.latest("id")
            r = self.client.post(f"/licencias/importar/{otra.pk}/", {"mapeo": ["aop", "fecha_presentacion"],
                                                                     "destino": "tramites", "importar": "1"}, follow=True)
            self.assertContains(r, "Las cargas van de a una")
            self.assertFalse(Tramite.objects.filter(aop__nombre="OTRA AOP").exists())
            pendientes.pop()()  # el hilo termina
            imp.refresh_from_db()
            self.assertEqual((imp.estado, "en_proceso" in imp.opciones), (Importacion.APLICADA, False))
            self.assertEqual(Tramite.objects.count(), 2)
            # Revertir también en segundo plano.
            self.client.post(f"/licencias/importar/{imp.pk}/revertir/", {"motivo": "Prueba"})
            pendientes.pop()()
        imp.refresh_from_db()
        self.assertEqual(imp.estado, Importacion.REVERTIDA)
        self.assertFalse(Tramite.objects.exists())

    def test_otra_hoja_del_mismo_archivo(self):
        imp = self.subir(IRAP=IRAP, Consulta_Categoria=CONSULTAS)
        self.importar(imp)
        r = self.client.get(f"/licencias/importar/{imp.pk}/")
        self.assertContains(r, "Importar otra hoja de este archivo")
        r = self.client.post(f"/licencias/importar/{imp.pk}/otra-hoja/", {"hoja": "Consulta_Categoria"})
        nueva = Importacion.objects.latest("id")
        self.assertRedirects(r, f"/licencias/importar/{nueva.pk}/", fetch_redirect_response=False)
        r = self.client.get(f"/licencias/importar/{nueva.pk}/")
        self.assertEqual((r.context["hoja"], r.context["destino"], r.context["validas"]), ("Consulta_Categoria", "consultas", 1))
        self.client.force_login(self.funcionario)
        self.assertEqual(self.client.post(f"/licencias/importar/{imp.pk}/otra-hoja/", {"hoja": "IRAP"}).status_code, 403)

    def test_reimportar_fila_sin_fecha_ni_anio(self):
        fila = [7, 117, "SACABA", None, None, None, None, "SIN AÑO", "IMA"] + [None] * 15
        self.importar(self.subir(IRAP=IRAP + [fila]))
        self.assertEqual(Tramite.objects.count(), 3)
        imp = self.subir(IRAP=IRAP + [fila])
        self.assertEqual(self.client.get(f"/licencias/importar/{imp.pk}/").context["validas"], 0)
