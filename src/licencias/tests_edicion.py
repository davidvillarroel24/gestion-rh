"""Etapa 11.3: agregar / editar trámites, AOP al vuelo, ficha de la AOP y papelera."""

from datetime import date

from core import roles
from core.models import Persona
from core.tests import cuadrado
from territorio.models import Municipio, Provincia, Region

from .models import AOP, Categoria, ConfiguracionLicencias, TipoDocumentoAmbiental, Tramite
from .tests import BaseLicencias


class EdicionTests(BaseLicencias):
    def setUp(self):
        region = Region.objects.create(nombre="Metropolitana")
        prov = Provincia.objects.create(nombre="Cercado", codigo="0301")
        self.cercado = Municipio.objects.create(nombre="Cochabamba", codigo_ine="030101", provincia=prov, region=region,
                                                geom=cuadrado(0))
        self.sacaba = Municipio.objects.create(nombre="Sacaba", codigo_ine="030901", provincia=prov, region=region,
                                               geom=cuadrado(2))
        self.ima = TipoDocumentoAmbiental.objects.get(sigla="IMA")
        self.cat4 = Categoria.objects.create(nombre="CAT 4", dias=10)
        self.admin = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.funcionario = self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS)

    def datos(self, **extra):
        base = {"aop_nombre": "Planta de áridos Sacaba", "municipios": [self.sacaba.pk], "representante": "Juan Pérez",
                "consultor": "Ana Rojas", "telefono": "70711111", "numero": "125", "fecha_presentacion": "2026-11-02",
                "tipo_documento": self.ima.pk, "tecnico": "Ing. Vargas", "categoria": self.cat4.pk}
        base.update(extra)
        return base

    def test_registrar_crea_aop_y_personas(self):
        self.client.force_login(self.admin)
        r = self.client.post("/licencias/nuevo/", self.datos())
        t = Tramite.objects.get()
        self.assertRedirects(r, f"/licencias/{t.pk}/", fetch_redirect_response=False)
        self.assertEqual(t.aop.nombre, "Planta de áridos Sacaba")
        self.assertEqual(list(t.aop.municipios.all()), [self.sacaba])
        self.assertEqual(t.aop.consultor.telefono, "70711111", "el teléfono va al consultor, como en la tabla")
        self.assertEqual(t.registrado_por, self.admin)
        self.assertEqual(t.tecnico, "Ing. Vargas")

    def test_reingreso_usa_la_aop_existente(self):
        """Aceptación 11.3: un reingreso de una AOP existente no la duplica."""
        self.client.force_login(self.funcionario)
        self.client.post("/licencias/nuevo/", self.datos())
        aop = AOP.objects.get()
        # Elegida de la lista (con id) …
        self.client.post("/licencias/nuevo/", self.datos(aop_id=aop.pk, numero="126"))
        # … o escrita igual con otras mayúsculas y espacios.
        self.client.post("/licencias/nuevo/", self.datos(aop_nombre="  PLANTA DE ÁRIDOS   sacaba ", numero="127"))
        self.assertEqual(AOP.objects.count(), 1)
        self.assertEqual(aop.tramites.count(), 3)
        self.assertEqual(Persona.objects.filter(nombre="Juan Pérez").count(), 1, "no duplica personas")

    def test_aop_parecida_pide_confirmar(self):
        self.client.force_login(self.admin)
        self.client.post("/licencias/nuevo/", self.datos())
        r = self.client.post("/licencias/nuevo/", self.datos(aop_nombre="Planta de aridos de Sacaba", numero="200"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Hay AOP con nombres parecidos")
        self.assertContains(r, 'data-nombre="Planta de áridos Sacaba"')
        self.assertEqual(AOP.objects.count(), 1)
        self.client.post("/licencias/nuevo/", self.datos(aop_nombre="Planta de aridos de Sacaba", numero="200", crear_aop="on"))
        self.assertEqual(AOP.objects.count(), 2, "confirmado, se crea")

    def test_numero_editable_con_aviso_de_repetidos_e_historial(self):
        """Aceptación 11.3: corregir un número de folder y ver el cambio en el historial."""
        self.client.force_login(self.admin)
        self.client.post("/licencias/nuevo/", self.datos(numero="300"))
        self.client.post("/licencias/nuevo/", self.datos(aop_nombre="Hotel Tunari", numero="301", crear_aop="on"))
        t = Tramite.objects.get(numero="301")
        r = self.client.post(f"/licencias/{t.pk}/", self.datos(aop_nombre="Hotel Tunari", numero="300"), follow=True)
        self.assertContains(r, "también lo tienen")
        self.assertContains(r, "numero: 301 → 300")
        self.assertContains(r, "Otros trámites con el número 300")

    def test_funcionario_no_ve_ni_cambia_columnas_ocultas(self):
        self.client.force_login(self.admin)
        self.client.post("/licencias/nuevo/", self.datos())
        t = Tramite.objects.get()
        self.client.force_login(self.funcionario)
        r = self.client.get(f"/licencias/{t.pk}/")
        self.assertNotContains(r, 'name="tecnico"')
        self.assertNotContains(r, 'name="categoria"')
        self.client.post(f"/licencias/{t.pk}/", self.datos(tecnico="Otro", categoria="", numero="999"))
        t.refresh_from_db()
        self.assertEqual((t.numero, t.tecnico, t.categoria), ("999", "Ing. Vargas", self.cat4),
                         "cambia lo que ve; lo oculto queda igual")
        # Si el administrador le habilita la columna, la ve.
        config = ConfiguracionLicencias.actual()
        config.columnas_funcionario += ["tecnico"]
        config.save()
        self.assertContains(self.client.get(f"/licencias/{t.pk}/"), 'name="tecnico"')

    def test_papelera_solo_administrador(self):
        self.client.force_login(self.admin)
        self.client.post("/licencias/nuevo/", self.datos())
        t = Tramite.objects.get()
        self.client.force_login(self.funcionario)
        self.assertEqual(self.client.post(f"/licencias/{t.pk}/eliminar/").status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(f"/licencias/{t.pk}/eliminar/")
        t.refresh_from_db()
        self.assertFalse(t.eliminado, "sin motivo no se borra (D41)")
        self.client.post(f"/licencias/{t.pk}/eliminar/", {"motivo": "Ingresado dos veces"})
        t.refresh_from_db()
        self.assertTrue(t.eliminado)
        self.assertEqual(t.history.first().history_change_reason, "A la papelera: Ingresado dos veces")
        self.assertContains(self.client.get(f"/licencias/{t.pk}/"), "A la papelera: Ingresado dos veces")
        self.assertNotContains(self.client.get("/licencias/"), f'href="/licencias/{t.pk}/"')
        self.assertContains(self.client.get("/licencias/?pestana=papelera"), f'href="/licencias/{t.pk}/"')
        self.client.force_login(self.funcionario)
        self.assertEqual(self.client.get(f"/licencias/{t.pk}/").status_code, 404, "el funcionario no ve la papelera")
        self.client.force_login(self.admin)
        self.client.post(f"/licencias/{t.pk}/restaurar/", {"motivo": "Era otro trámite"})
        t.refresh_from_db()
        self.assertFalse(t.eliminado)
        self.assertEqual(self.client.post(f"/licencias/{t.pk}/otra-cosa/", {"motivo": "x"}).status_code, 404)

    def test_ficha_aop(self):
        self.client.force_login(self.admin)
        self.client.post("/licencias/nuevo/", self.datos())
        self.client.post("/licencias/nuevo/", self.datos(numero="126", fecha_presentacion="2025-10-01"))
        aop = AOP.objects.get()
        r = self.client.get(f"/licencias/aop/{aop.pk}/")
        self.assertContains(r, "2 trámites")
        self.assertContains(r, f"/licencias/nuevo/?aop={aop.pk}")
        # Editar los datos de la AOP (valen para todos sus trámites).
        r = self.client.post(f"/licencias/aop/{aop.pk}/", {"nombre": "Planta de áridos Sacaba Norte",
                                                           "municipios": [self.sacaba.pk, self.cercado.pk],
                                                           "representante": "Juan Pérez", "consultor": "", "telefono": "4401"})
        aop.refresh_from_db()
        self.assertEqual(aop.nombre, "Planta de áridos Sacaba Norte")
        self.assertEqual(aop.municipios.count(), 2)
        self.assertIsNone(aop.consultor)
        self.assertEqual(aop.representante.telefono, "4401")
        # Nombre igual a otra AOP: no se permite.
        AOP.objects.create(nombre="Hotel Tunari")
        r = self.client.post(f"/licencias/aop/{aop.pk}/", {"nombre": "HOTEL tunari"})
        self.assertContains(r, "Ya existe la AOP")
        # «Nuevo trámite de esta AOP» llega con la AOP elegida.
        self.assertContains(self.client.get(f"/licencias/nuevo/?aop={aop.pk}"), 'value="Planta de áridos Sacaba Norte"')

    def test_buscar_aop_y_proyecto(self):
        self.client.force_login(self.funcionario)
        self.client.post("/licencias/nuevo/", self.datos())
        r = self.client.get("/licencias/buscar/", {"que": "aop", "q": "aridos sac"}).json()
        self.assertEqual(r["resultados"][0]["texto"], "Planta de áridos Sacaba")
        self.assertEqual(r["resultados"][0]["municipios"], [self.sacaba.pk])
        self.assertEqual(r["resultados"][0]["tramites"], 1)
        # El funcionario no tiene la columna «proyecto»: no busca proyectos.
        self.assertEqual(self.client.get("/licencias/buscar/", {"que": "proyecto", "q": "RIE"}).json()["resultados"], [])

    def test_fecha_resultado_no_anterior(self):
        self.client.force_login(self.admin)
        r = self.client.post("/licencias/nuevo/", self.datos(fecha_resultado="2026-10-01"))
        self.assertContains(r, "No puede ser anterior a la fecha de presentación")
        self.assertFalse(Tramite.objects.exists())

    def test_tabla_enlaza_y_boton_nuevo(self):
        self.client.force_login(self.funcionario)
        self.client.post("/licencias/nuevo/", self.datos())
        t = Tramite.objects.get()
        r = self.client.get("/licencias/")
        self.assertContains(r, 'href="/licencias/nuevo/"')
        self.assertContains(r, f'data-href="/licencias/{t.pk}/"')
        self.assertEqual(t.fecha_presentacion, date(2026, 11, 2))


class UsuariosConAccesoTests(BaseLicencias):
    """Crear usuarios con acceso a proyectos (visor), a licencias o a ambos; cada uno entra a lo suyo."""

    def datos(self, **extra):
        base = {"first_name": "Ana", "last_name": "Rojas", "username": "arojas", "email": "", "is_active": "on",
                "contrasena": "Licencias-2026-segura", "contrasena2": "Licencias-2026-segura"}
        base.update(extra)
        return base

    def grupo(self, nombre):
        from django.contrib.auth.models import Group
        return Group.objects.get(name=nombre).pk

    def test_superusuario_crea_usuario_solo_de_licencias(self):
        self.client.force_login(self.usuario("root", superusuario=True))
        r = self.client.get("/usuarios/nuevo/")
        self.assertContains(r, 'name="rol"')
        self.assertContains(r, 'name="rol_licencias"')
        r = self.client.post("/usuarios/nuevo/", self.datos(rol_licencias=self.grupo(roles.FUNCIONARIO_LICENCIAS)))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        u = self.usuario_creado()
        self.assertFalse(u.is_staff, "los de licencias no entran a la administración de Django")
        self.client.force_login(u)
        self.assertRedirects(self.client.get("/"), "/cambiar-clave/", fetch_redirect_response=False,
                             msg_prefix="primero cambia la contraseña que le dieron")
        u.debe_cambiar_clave = False
        u.save()
        self.assertRedirects(self.client.get("/"), "/licencias/", fetch_redirect_response=False)

    def test_superusuario_da_visor_y_licencias(self):
        self.client.force_login(self.usuario("root", superusuario=True))
        self.client.post("/usuarios/nuevo/", self.datos(rol=self.grupo(roles.CONSULTA),
                                                       rol_licencias=self.grupo(roles.ADMIN_LICENCIAS)))
        u = self.usuario_creado()
        self.assertEqual(set(u.groups.values_list("name", flat=True)), {roles.CONSULTA, roles.ADMIN_LICENCIAS})
        u.debe_cambiar_clave = False
        u.save()
        self.client.force_login(u)
        self.assertRedirects(self.client.get("/"), "/visor/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/licencias/configuracion/").status_code, 200)

    def test_sin_ningun_acceso_no_se_crea(self):
        self.client.force_login(self.usuario("root", superusuario=True))
        r = self.client.post("/usuarios/nuevo/", self.datos())
        self.assertContains(r, "Elija al menos un acceso")

    def test_administrador_de_proyectos_no_asigna_licencias(self):
        jefa = self.usuario("jefa", roles.ADMINISTRADOR)
        self.client.force_login(jefa)
        self.assertNotContains(self.client.get("/usuarios/nuevo/"), 'name="rol_licencias"')
        # Al editar a alguien que también es de licencias, ese rol se conserva.
        u = self.usuario("mixto", roles.CONSULTA)
        u.creado_por = jefa
        u.save()
        u.groups.add(self.grupo(roles.FUNCIONARIO_LICENCIAS))
        r = self.client.post(f"/usuarios/{u.pk}/", self.datos(username="mixto", rol=self.grupo(roles.ADMINISTRADOR),
                                                             contrasena="", contrasena2=""))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.assertEqual(set(u.groups.values_list("name", flat=True)), {roles.ADMINISTRADOR, roles.FUNCIONARIO_LICENCIAS})

    def test_administrador_de_licencias_gestiona_solo_los_suyos(self):
        jefe = self.usuario("jefe-lic", roles.ADMIN_LICENCIAS)
        self.client.force_login(jefe)
        self.assertContains(self.client.get("/licencias/"), 'href="/usuarios/"')
        r = self.client.get("/usuarios/nuevo/")
        self.assertNotContains(r, 'name="rol"')
        self.assertNotContains(r, 'name="unidades"')
        self.client.post("/usuarios/nuevo/", self.datos(rol_licencias=self.grupo(roles.FUNCIONARIO_LICENCIAS)))
        self.assertTrue(self.usuario_creado().groups.filter(name=roles.FUNCIONARIO_LICENCIAS).exists())
        de_proyectos = self.usuario("tecnico", roles.TECNICO)
        self.assertNotContains(self.client.get("/usuarios/"), "tecnico")
        self.assertEqual(self.client.get(f"/usuarios/{de_proyectos.pk}/").status_code, 404)

    def usuario_creado(self):
        from core.models import Usuario
        return Usuario.objects.get(username="arojas")


class VisorLicenciasTests(BaseLicencias):
    def test_superusuario_tiene_boton_de_licencias_en_el_visor(self):
        self.client.force_login(self.usuario("root", superusuario=True))
        permisos = self.client.get("/visor/api/config/").json()["permisos"]
        self.assertTrue(permisos["licencias"])
        self.assertTrue(permisos["administra_licencias"])
        self.assertContains(self.client.get("/visor/"), 'licencias: "/licencias/"')

    def test_administrador_de_proyectos_sin_licencias(self):
        self.client.force_login(self.usuario("jefa", roles.ADMINISTRADOR))
        permisos = self.client.get("/visor/api/config/").json()["permisos"]
        self.assertFalse(permisos["licencias"])


class SugerenciasPersonasTests(BaseLicencias):
    def test_personas_se_buscan_al_escribir(self):
        from core.models import Persona
        Persona.objects.create(nombre="Juan Pérez")
        Persona.objects.create(nombre="Ana Rojas")
        self.client.force_login(self.usuario("recepcion", roles.FUNCIONARIO_LICENCIAS))
        r = self.client.get("/licencias/nuevo/")
        self.assertNotContains(r, '<option value="Juan Pérez">', msg_prefix="la página no trae a todas las personas")
        self.assertEqual(self.client.get("/licencias/buscar/", {"que": "persona", "q": "pér"}).json(),
                         {"resultados": [{"texto": "Juan Pérez"}]})
