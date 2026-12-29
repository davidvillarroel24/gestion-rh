import json

from django.contrib.auth.models import Group
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.exceptions import ValidationError
from django.forms import modelform_factory
from django.test import TestCase

from territorio.models import Municipio, Provincia, Region

from . import alcance, roles
from .admin import CatalogoForm
from .models import Acceso, TipoEvento, Unidad, Usuario
from .roles import sincronizar_roles
from .texto import normalizar, similitud


def cuadrado(x):
    return MultiPolygon(Polygon(((x, 0), (x + 1, 0), (x + 1, 1), (x, 1), (x, 0))), srid=4326)


class TextoTests(TestCase):
    def test_normalizar(self):
        self.assertEqual(normalizar("  Gestión   de RIESGOS. "), "gestion de riesgos")

    def test_similitud(self):
        self.assertEqual(similitud("observacion", "observacion"), 1.0)
        self.assertGreaterEqual(similitud("paralizacion", "paralizacion temporal"), 0.8)
        self.assertLess(similitud("riego", "residuos solidos"), 0.8)


class CatalogoTests(TestCase):
    def test_no_permite_duplicado_normalizado(self):
        TipoEvento.objects.create(nombre="Observación")
        with self.assertRaises(ValidationError):
            TipoEvento(nombre="OBSERVACION ").full_clean()

    def test_parecidos(self):
        TipoEvento.objects.create(nombre="Paralización")
        self.assertEqual([p.nombre for p in TipoEvento.parecidos("Paralizacion temporal")], ["Paralización"])

    def test_formulario_admin_pide_confirmar_parecido(self):
        # El admin arma el formulario así (modelform_factory con CatalogoForm como base).
        Form = modelform_factory(TipoEvento, form=CatalogoForm, fields=["nombre", "activo"])
        TipoEvento.objects.create(nombre="Paralización")
        form = Form(data={"nombre": "Paralizacion temporal", "activo": True})
        self.assertFalse(form.is_valid())
        self.assertIn("Se parece a", str(form.errors))
        form = Form(data={"nombre": "Paralizacion temporal", "activo": True, "confirmar_parecido": True})
        self.assertTrue(form.is_valid(), form.errors)
        form = Form(data={"nombre": "PARALIZACIÓN", "activo": True, "confirmar_parecido": True})
        self.assertFalse(form.is_valid(), "un duplicado exacto no se acepta ni confirmando")


class BaseRolesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sincronizar_roles()
        region = Region.objects.create(nombre="Valles")
        provincia = Provincia.objects.create(codigo="0314", nombre="Punata")
        cls.punata = Municipio.objects.create(nombre="Punata", codigo_ine="031401", provincia=provincia,
                                              region=region, geom=cuadrado(0))
        cls.tacachi = Municipio.objects.create(nombre="Tacachi", codigo_ine="031404", provincia=provincia,
                                               region=region, geom=cuadrado(2))
        cls.riego = Unidad.objects.get_or_create(clave="riego", defaults={"nombre": "Riego"})[0]
        cls.residuos = Unidad.objects.get_or_create(clave="residuos solidos", defaults={"nombre": "Residuos Sólidos"})[0]

    def crear(self, username, rol=None, unidades=(), municipios=()):
        u = Usuario.objects.create_user(username, password="clave-de-prueba-123")
        if rol:
            u.groups.add(Group.objects.get(name=rol))
        u.unidades.set(unidades)
        u.municipios.set(municipios)
        return Usuario.objects.get(pk=u.pk)


class RolesTests(BaseRolesTests):
    def test_existen_los_cinco_roles(self):
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), set(roles.ROLES))

    def test_permisos(self):
        tecnico = self.crear("tec", roles.TECNICO)
        consulta = self.crear("con", roles.CONSULTA)
        encargado = self.crear("enc", roles.ENCARGADO_MUNICIPAL)
        self.assertTrue(tecnico.has_perm("core.add_tipoevento"))
        self.assertFalse(tecnico.has_perm("core.add_unidad"))
        self.assertTrue(consulta.has_perm("territorio.view_municipio"))
        self.assertFalse(consulta.has_perm("core.change_tipoevento"))
        self.assertFalse(encargado.has_perm("core.view_usuario"), "los usuarios no entran por el comodín core.*")
        self.assertTrue(self.crear("adm", roles.ADMINISTRADOR).has_perm("core.change_usuario"))


class AlcanceTests(BaseRolesTests):
    def test_encargado_solo_ve_su_municipio(self):
        enc = self.crear("enc", roles.ENCARGADO_MUNICIPAL, municipios=[self.punata])
        self.assertEqual(list(alcance.municipios_visibles(enc)), [self.punata])
        qs = alcance.filtrar(Municipio.objects.all(), enc, campo_municipio="pk")
        self.assertEqual(list(qs), [self.punata])

    def test_tecnico_solo_ve_su_unidad(self):
        tec = self.crear("tec", roles.TECNICO, unidades=[self.riego])
        self.assertEqual(list(alcance.unidades_visibles(tec)), [self.riego])
        self.assertEqual(list(alcance.filtrar(Unidad.objects.all(), tec, campo_unidad="pk")), [self.riego])
        self.assertEqual(alcance.municipios_visibles(tec).count(), 2)

    def test_consulta_ve_todo_y_sin_rol_nada(self):
        self.assertEqual(alcance.filtrar(Municipio.objects.all(), self.crear("con", roles.CONSULTA)).count(), 2)
        self.assertEqual(alcance.filtrar(Municipio.objects.all(), self.crear("nadie"), campo_municipio="pk").count(), 0)

    def test_roles_combinados_suman_alcance(self):
        u = self.crear("ambos", roles.TECNICO, unidades=[self.riego], municipios=[self.tacachi])
        u.groups.add(Group.objects.get(name=roles.ENCARGADO_MUNICIPAL))
        u = Usuario.objects.get(pk=u.pk)
        self.assertEqual(alcance.filtrar(Unidad.objects.all(), u, campo_unidad="pk").count(), 1)
        self.assertEqual(alcance.filtrar(Municipio.objects.all(), u, campo_municipio="pk").count(), 1)


class CatalogoApiTests(BaseRolesTests):
    url = "/catalogos/tipos-evento/"

    def post(self, **datos):
        return self.client.post(self.url, json.dumps(datos), content_type="application/json")

    def test_requiere_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_crear_existente_parecido_y_confirmar(self):
        self.client.force_login(self.crear("tec", roles.TECNICO))
        r = self.post(nombre="Paralización")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.post(nombre=" PARALIZACION ").json()["existente"], True)
        r = self.post(nombre="Paralizacion temporal")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["parecidos"][0]["nombre"], "Paralización")
        self.assertEqual(self.post(nombre="Paralizacion temporal", confirmar=1).status_code, 201)
        self.assertEqual(TipoEvento.objects.count(), 2)

    def test_buscar(self):
        TipoEvento.objects.create(nombre="Ampliación de plazo")
        self.client.force_login(self.crear("con", roles.CONSULTA))
        self.assertEqual(self.client.get(self.url, {"q": "AMPLIACION"}).json()[0]["nombre"], "Ampliación de plazo")

    def test_sin_permiso_para_crear(self):
        self.client.force_login(self.crear("con", roles.CONSULTA))
        self.assertEqual(self.post(nombre="Visita").status_code, 403)
        self.client.force_login(self.crear("tec", roles.TECNICO))
        r = self.client.post("/catalogos/unidades/", json.dumps({"nombre": "Nueva"}), content_type="application/json")
        self.assertEqual(r.status_code, 403, "solo el administrador crea unidades")

    def test_catalogo_inexistente(self):
        self.client.force_login(self.crear("adm", roles.ADMINISTRADOR))
        self.assertEqual(self.client.get("/catalogos/nada/").status_code, 404)


class AdminTests(BaseRolesTests):
    def test_paginas_del_admin_abren(self):
        from django.contrib import admin

        from django.test import RequestFactory

        root = Usuario.objects.create_superuser("root", password="clave-de-prueba-123")
        self.client.force_login(root)
        pedido = RequestFactory().get("/admin/")
        pedido.user = root
        for modelo, modelo_admin in admin.site._registry.items():
            info = (modelo._meta.app_label, modelo._meta.model_name)
            self.assertEqual(self.client.get(f"/admin/{info[0]}/{info[1]}/").status_code, 200, info)
            # Los registros de solo lectura (ej. accesos) no se pueden agregar a mano.
            esperado = 200 if modelo_admin.has_add_permission(pedido) else 403
            url = f"/admin/{info[0]}/{info[1]}/add/"
            self.assertEqual(self.client.get(url).status_code, esperado, url)
        self.assertEqual(self.client.get(f"/admin/territorio/municipio/{self.punata.pk}/change/").status_code, 200)
        self.assertEqual(self.client.get(f"/admin/territorio/municipio/{self.punata.pk}/history/").status_code, 200)


class InicioTests(BaseRolesTests):
    def test_redirige_al_login(self):
        r = self.client.get("/")
        self.assertRedirects(r, "/ingresar/?next=/", fetch_redirect_response=False)

    def test_despues_del_login_va_a_su_pagina_principal(self):
        self.crear("enc", roles.ENCARGADO_MUNICIPAL, municipios=[self.tacachi])
        r = self.client.post("/ingresar/", {"username": "enc", "password": "clave-de-prueba-123"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/"), "/visor/", fetch_redirect_response=False)


class UsuariosTests(BaseRolesTests):
    def setUp(self):
        self.admin = self.crear("jefa", roles.ADMINISTRADOR)
        self.client.force_login(self.admin)
        self.tecnico = Group.objects.get(name=roles.TECNICO)

    def datos(self, **cambios):
        return {"first_name": "Ana", "last_name": "Rojas", "username": "arojas", "email": "", "is_active": "on",
                "rol": self.tecnico.pk, "unidades": [self.riego.pk], "contrasena": "Riego-2026-segura",
                "contrasena2": "Riego-2026-segura", **cambios}

    def test_solo_el_administrador(self):
        self.client.force_login(self.crear("tec", roles.TECNICO, unidades=[self.riego]))
        self.assertEqual(self.client.get("/usuarios/").status_code, 403)
        self.assertEqual(self.client.post("/usuarios/nuevo/", self.datos()).status_code, 403)
        self.assertNotContains(self.client.get("/importar/"), 'href="/usuarios/"')

    def test_crear_tecnico_con_su_area(self):
        self.assertContains(self.client.get("/importar/"), 'href="/usuarios/"', msg_prefix="enlace solo para el admin")
        r = self.client.post("/usuarios/nuevo/", self.datos())
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        u = Usuario.objects.get(username="arojas")
        self.assertEqual([g.name for g in u.groups.all()], [roles.TECNICO])
        self.assertEqual(list(u.unidades.all()), [self.riego])
        self.assertTrue(u.is_staff, "edita sus proyectos en la administración")
        self.assertTrue(u.check_password("Riego-2026-segura"))
        self.assertContains(self.client.get("/usuarios/", {"q": "rojas"}), "arojas")

    def test_validaciones(self):
        r = self.client.post("/usuarios/nuevo/", self.datos(unidades=[], contrasena2="otra"))
        self.assertContains(r, "necesita al menos un área")
        self.assertContains(r, "no coinciden")
        encargado = Group.objects.get(name=roles.ENCARGADO_MUNICIPAL)
        self.assertContains(self.client.post("/usuarios/nuevo/", self.datos(rol=encargado.pk)), "al menos un municipio")
        self.assertFalse(Usuario.objects.filter(username="arojas").exists())

    def test_editar_cambia_rol_y_no_toca_la_contrasena(self):
        u = self.crear("ana", roles.TECNICO, unidades=[self.riego])
        Usuario.objects.filter(pk=u.pk).update(creado_por=self.admin)
        consulta = Group.objects.get(name=roles.CONSULTA)
        r = self.client.post(f"/usuarios/{u.pk}/", self.datos(username="ana", rol=consulta.pk, unidades=[],
                                                             contrasena="", contrasena2="", is_active="",
                                                             motivo_estado="Dejó la institución"))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        u.refresh_from_db()
        self.assertEqual([g.name for g in u.groups.all()], [roles.CONSULTA], "el rol nuevo reemplaza al anterior")
        self.assertFalse(u.is_staff or u.is_active)
        self.assertTrue(u.check_password("clave-de-prueba-123"))
        acceso = u.accesos.get(evento=Acceso.CUENTA_DESACTIVADA)
        self.assertEqual((acceso.motivo, acceso.actor), ("Dejó la institución", self.admin))

    def test_desactivar_o_reactivar_pide_motivo(self):
        u = self.crear("ana", roles.CONSULTA)
        Usuario.objects.filter(pk=u.pk).update(creado_por=self.admin)
        consulta = Group.objects.get(name=roles.CONSULTA)
        r = self.client.post(f"/usuarios/{u.pk}/", self.datos(username="ana", rol=consulta.pk, unidades=[],
                                                             contrasena="", contrasena2="", is_active=""))
        self.assertContains(r, "Escriba por qué se desactiva la cuenta")
        u.refresh_from_db()
        self.assertTrue(u.is_active)
        Usuario.objects.filter(pk=u.pk).update(is_active=False)
        r = self.client.post(f"/usuarios/{u.pk}/", self.datos(username="ana", rol=consulta.pk, unidades=[],
                                                             contrasena="", contrasena2="", motivo_estado="Volvió"))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.assertEqual(u.accesos.get(evento=Acceso.CUENTA_REACTIVADA).motivo, "Volvió")

    def test_no_puede_desactivarse_ni_editarse(self):
        self.assertEqual(self.client.get(f"/usuarios/{self.admin.pk}/").status_code, 404,
                         "a un administrador lo gestiona quien lo creó")
        root = Usuario.objects.create_superuser("root", password="clave-de-prueba-123")
        self.client.force_login(root)
        r = self.client.post(f"/usuarios/{root.pk}/", self.datos(username="root", is_active="", contrasena="", contrasena2=""))
        self.assertContains(r, "No puede desactivar su propio usuario")

    def test_administrador_no_edita_superusuarios(self):
        root = Usuario.objects.create_superuser("root", password="clave-de-prueba-123")
        self.assertEqual(self.client.get(f"/usuarios/{root.pk}/").status_code, 404)


PNG_1x1 = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                        "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


class LogoTests(BaseRolesTests):
    """Logotipos para la imagen exportada del mapa: se suben en la administración y se sirven solo con sesión."""

    def setUp(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ajuste = override_settings(MEDIA_ROOT=carpeta.name)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        from .models import Logo

        self.Logo = Logo
        self.subir = lambda nombre, datos=PNG_1x1: SimpleUploadedFile(nombre, datos, content_type="image/png")
        self.gobernacion = Logo.objects.create(nombre="Gobernación", imagen=self.subir("gober.png"), orden=1)
        self.inactivo = Logo.objects.create(nombre="Viejo", imagen=self.subir("viejo.png"), orden=2, activo=False)

    def test_se_sirve_con_sesion_y_su_tipo(self):
        url = f"/logos/{self.gobernacion.pk}/"
        self.assertEqual(self.client.get(url).status_code, 302, "sin sesión va al login")
        self.client.force_login(self.crear("consulta", roles.CONSULTA))
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertEqual(b"".join(r.streaming_content), PNG_1x1)

    def test_solo_imagenes_y_hasta_2_mb(self):
        logo = self.Logo(nombre="Script", imagen=self.subir("malo.svg"))
        with self.assertRaises(ValidationError):
            logo.full_clean()
        logo = self.Logo(nombre="Grande", imagen=self.subir("grande.png", b"0" * (2 * 1024 * 1024 + 1)))
        with self.assertRaises(ValidationError):
            logo.full_clean()

    def test_el_visor_recibe_los_activos_en_orden(self):
        self.Logo.objects.create(nombre="Lema", imagen=self.subir("lema.png"), orden=0)
        self.client.force_login(self.crear("consulta", roles.CONSULTA))
        logos = self.client.get("/visor/api/config/").json()["logos"]
        self.assertEqual([x["nombre"] for x in logos], ["Lema", "Gobernación"])
        self.assertTrue(logos[1]["url"].startswith(f"/logos/{self.gobernacion.pk}/?v="))

    def test_se_administran_desde_el_visor_sin_la_administracion(self):
        import json
        import os

        api = "/visor/api/logos/"
        self.client.force_login(self.crear("consulta", roles.CONSULTA))
        self.assertFalse(self.client.get("/visor/api/config/").json()["permisos"]["logos"])
        self.assertEqual(self.client.get(api).status_code, 403)
        self.assertEqual(self.client.post(api, {"nombre": "X", "imagen": self.subir("x.png")}).status_code, 403)

        self.client.force_login(self.crear("tecnico", roles.TECNICO))
        self.assertTrue(self.client.get("/visor/api/config/").json()["permisos"]["logos"])
        self.assertEqual([x["nombre"] for x in self.client.get(api).json()], ["Gobernación", "Viejo"], "incluye inactivos")
        # Subir: queda último; lo que no es imagen se rechaza.
        r = self.client.post(api, {"nombre": "Escudo", "imagen": self.subir("escudo.png")})
        self.assertEqual(r.status_code, 201)
        nuevo = self.Logo.objects.get(pk=r.json()["id"])
        self.assertEqual((nuevo.nombre, nuevo.orden, nuevo.activo), ("Escudo", 3, True))
        self.assertEqual(self.client.post(api, {"imagen": self.subir("malo.svg")}).status_code, 400)
        self.assertEqual(self.client.post(api, {"nombre": "Sin imagen"}).status_code, 400)
        # Cambiar nombre, orden y activo.
        r = self.client.patch(f"{api}{nuevo.pk}/", json.dumps({"nombre": "Escudo CBBA", "orden": 0, "activo": False}),
                              content_type="application/json")
        self.assertEqual(r.status_code, 200)
        nuevo.refresh_from_db()
        self.assertEqual((nuevo.nombre, nuevo.orden, nuevo.activo), ("Escudo CBBA", 0, False))
        # Borrar: también el archivo.
        archivo = nuevo.imagen.path
        self.assertTrue(os.path.exists(archivo))
        self.assertEqual(self.client.delete(f"{api}{nuevo.pk}/").status_code, 200)
        self.assertFalse(self.Logo.objects.filter(pk=nuevo.pk).exists())
        self.assertFalse(os.path.exists(archivo))
