"""Contraseña provisoria y cambio obligatorio, restablecer (solo quien creó o el superusuario), administradores de
área y auditoría de accesos/sesiones."""

from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session

from . import alcance, roles
from .models import Acceso, Usuario
from .tests import BaseRolesTests

CLAVE = "Provisoria-2026-x"
NUEVA = "Mi-clave-propia-77"


class Base(BaseRolesTests):
    def setUp(self):
        self.root = Usuario.objects.create_superuser("root", password="clave-de-prueba-123")

    def grupo(self, nombre):
        return Group.objects.get(name=nombre).pk

    def datos(self, **cambios):
        return {"first_name": "Ana", "last_name": "Rojas", "username": "arojas", "email": "", "is_active": "on",
                "rol": self.grupo(roles.TECNICO), "unidades": [self.riego.pk], "contrasena": CLAVE,
                "contrasena2": CLAVE, **cambios}

    def ingresar(self, username, clave, **extra):
        return self.client.post("/ingresar/", {"username": username, "password": clave}, **extra)


class ClaveObligatoriaTests(Base):
    def test_primer_ingreso_obliga_a_cambiar_la_contrasena(self):
        self.client.force_login(self.root)
        self.client.post("/usuarios/nuevo/", self.datos())
        ana = Usuario.objects.get(username="arojas")
        self.assertTrue(ana.debe_cambiar_clave)
        self.assertEqual(ana.creado_por, self.root)
        self.client.logout()

        self.ingresar("arojas", CLAVE)
        self.assertRedirects(self.client.get("/visor/"), "/cambiar-clave/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/visor/api/config/", HTTP_ACCEPT="application/json").status_code, 403)
        r = self.client.post("/cambiar-clave/", {"old_password": CLAVE, "new_password1": CLAVE, "new_password2": CLAVE})
        self.assertContains(r, "distinta de la actual")
        r = self.client.post("/cambiar-clave/", {"old_password": CLAVE, "new_password1": NUEVA, "new_password2": NUEVA})
        self.assertRedirects(r, "/visor/", fetch_redirect_response=False)
        ana.refresh_from_db()
        self.assertFalse(ana.debe_cambiar_clave)
        self.assertEqual(self.client.get("/visor/").status_code, 200, "sigue con la sesión abierta")
        eventos = list(Acceso.objects.filter(usuario=ana).values_list("evento", flat=True))
        self.assertEqual(eventos, [Acceso.CAMBIO_CLAVE, Acceso.INGRESO])

    def test_cambiar_la_propia_contrasena_cuando_quiera(self):
        tec = self.crear("tec", roles.TECNICO, unidades=[self.riego])
        self.client.force_login(tec)
        self.assertContains(self.client.get("/reportes/"), 'href="/mi-cuenta/"')
        self.assertContains(self.client.get("/mi-cuenta/"), 'href="/cambiar-clave/"')
        r = self.client.post("/mi-cuenta/", {"first_name": "Teo", "last_name": "Vargas", "email": "teo@ejemplo.bo",
                                             "is_superuser": "on", "is_active": ""})
        self.assertRedirects(r, "/mi-cuenta/", fetch_redirect_response=False)
        tec.refresh_from_db()
        self.assertEqual((tec.get_full_name(), tec.email), ("Teo Vargas", "teo@ejemplo.bo"))
        self.assertTrue(tec.is_active and not tec.is_superuser, "solo sus datos, no su acceso")
        self.assertContains(self.client.get("/cambiar-clave/"), "Contraseña actual")


class RestablecerTests(Base):
    def setUp(self):
        super().setUp()
        self.jefa = self.crear("jefa", roles.ADMINISTRADOR)
        self.otro_admin = self.crear("otro", roles.ADMINISTRADOR)
        self.client.force_login(self.jefa)
        self.client.post("/usuarios/nuevo/", self.datos())
        self.ana = Usuario.objects.get(username="arojas")
        Usuario.objects.filter(pk=self.ana.pk).update(debe_cambiar_clave=False)

    def test_quien_lo_creo_restablece_la_contrasena(self):
        self.assertContains(self.client.get("/usuarios/"), f'/usuarios/{self.ana.pk}/#clave')
        sesion = self.client_de(self.ana)
        r = self.client.post(f"/usuarios/{self.ana.pk}/", self.datos(contrasena="Otra-provisoria-9", contrasena2="Otra-provisoria-9"))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password("Otra-provisoria-9"))
        self.assertTrue(self.ana.debe_cambiar_clave)
        a = Acceso.objects.get(evento=Acceso.CLAVE_RESTABLECIDA)
        self.assertEqual((a.usuario, a.actor), (self.ana, self.jefa))
        self.assertRedirects(sesion.get("/visor/"), "/ingresar/?next=/visor/", fetch_redirect_response=False,
                             msg_prefix="sus sesiones abiertas se cierran")

    def test_otro_administrador_no_lo_ve_ni_lo_restablece(self):
        self.client.force_login(self.otro_admin)
        self.assertNotContains(self.client.get("/usuarios/"), "arojas")
        self.assertEqual(self.client.get(f"/usuarios/{self.ana.pk}/").status_code, 404)
        self.assertEqual(self.client.post(f"/usuarios/{self.ana.pk}/", self.datos()).status_code, 404)

    def test_el_superusuario_restablece_a_cualquiera(self):
        self.client.force_login(self.root)
        self.assertContains(self.client.get(f"/usuarios/{self.ana.pk}/"), 'id="clave"')
        self.client.post(f"/usuarios/{self.ana.pk}/", self.datos(contrasena="Otra-provisoria-9", contrasena2="Otra-provisoria-9"))
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.check_password("Otra-provisoria-9"))
        self.assertEqual(Acceso.objects.get(evento=Acceso.CLAVE_RESTABLECIDA).actor, self.root)

    def test_editar_sin_contrasena_no_la_toca(self):
        self.client.post(f"/usuarios/{self.ana.pk}/", self.datos(first_name="Anita", contrasena="", contrasena2=""))
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.first_name, "Anita")
        self.assertTrue(self.ana.check_password(CLAVE))
        self.assertFalse(self.ana.debe_cambiar_clave)

    def client_de(self, usuario):
        from django.test import Client
        c = Client()
        c.force_login(usuario)
        self.assertEqual(c.get("/visor/").status_code, 200)
        return c


class AdministradorDeAreaTests(Base):
    def setUp(self):
        super().setUp()
        self.de_riego = self.crear("jefe-riego", roles.ADMINISTRADOR, unidades=[self.riego])
        self.client.force_login(self.de_riego)

    def test_su_alcance_es_su_area(self):
        self.assertEqual(alcance.areas_administradas(self.de_riego), [self.riego])
        self.assertFalse(alcance.ve_todo(self.de_riego))
        self.assertEqual(list(alcance.unidades_visibles(self.de_riego)), [self.riego])
        global_ = self.crear("jefa", roles.ADMINISTRADOR)
        self.assertTrue(alcance.ve_todo(global_), "sin áreas marcadas, administra todo")

    def test_solo_crea_usuarios_de_su_area(self):
        r = self.client.get("/usuarios/nuevo/")
        self.assertNotContains(r, f">{roles.CONSULTA}</option>")
        self.assertNotContains(r, f">{roles.ENCARGADO_MUNICIPAL}</option>")
        self.assertContains(r, f">{roles.TECNICO}</option>")
        self.assertNotContains(r, "Residuos Sólidos")
        self.assertNotContains(r, 'name="municipios"')
        r = self.client.post("/usuarios/nuevo/", self.datos(unidades=[self.residuos.pk]))
        self.assertEqual(r.status_code, 200, "otra área: no es una opción válida")
        r = self.client.post("/usuarios/nuevo/", self.datos(rol=self.grupo(roles.CONSULTA)))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Usuario.objects.filter(username="arojas").exists())
        # Un administrador de (una parte de) su área.
        r = self.client.post("/usuarios/nuevo/", self.datos(rol=self.grupo(roles.ADMINISTRADOR), unidades=[]))
        self.assertContains(r, "Elija las áreas que administrará")
        r = self.client.post("/usuarios/nuevo/", self.datos(rol=self.grupo(roles.ADMINISTRADOR)))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        sub = Usuario.objects.get(username="arojas")
        self.assertEqual((sub.creado_por, alcance.areas_administradas(sub)), (self.de_riego, [self.riego]))


class AccesosTests(Base):
    def test_registra_ingresos_salidas_y_fallidos_con_ip(self):
        tec = self.crear("tec", roles.TECNICO, unidades=[self.riego])
        self.ingresar("tec", "mala", REMOTE_ADDR="10.0.0.5", HTTP_X_FORWARDED_FOR="1.1.1.1, 200.87.1.2")
        self.ingresar("noexiste", "x")
        self.ingresar("tec", "clave-de-prueba-123", HTTP_USER_AGENT="Edge de prueba")
        self.client.post("/salir/")
        fallido = Acceso.objects.filter(evento=Acceso.FALLIDO).order_by("id").first()
        self.assertEqual((fallido.usuario, fallido.ip), (tec, "200.87.1.2"), "la IP la agrega el proxy al final")
        self.assertTrue(Acceso.objects.filter(evento=Acceso.FALLIDO, usuario=None, nombre_usuario="(desconocido)").exists())
        self.assertFalse(Acceso.objects.filter(nombre_usuario="noexiste").exists(), "lo escrito en un usuario inexistente no se guarda")
        ingreso = Acceso.objects.get(evento=Acceso.INGRESO)
        self.assertEqual((ingreso.usuario, ingreso.navegador), (tec, "Edge de prueba"))
        self.assertTrue(ingreso.sesion)
        self.assertTrue(Acceso.objects.filter(evento=Acceso.SALIDA, usuario=tec, sesion=ingreso.sesion).exists())

    def test_pagina_de_accesos_y_cerrar_sesion(self):
        jefa = self.crear("jefa", roles.ADMINISTRADOR)
        self.client.force_login(jefa)
        self.client.post("/usuarios/nuevo/", self.datos())
        ana = Usuario.objects.get(username="arojas")
        ajeno = self.crear("ajeno", roles.TECNICO, unidades=[self.riego])
        from django.test import Client
        for u, clave in ((ana, CLAVE), (ajeno, "clave-de-prueba-123")):
            Client().post("/ingresar/", {"username": u.username, "password": clave})

        r = self.client.get("/usuarios/accesos/")
        self.assertContains(r, "arojas")
        self.assertNotContains(r, "ajeno", msg_prefix="solo sus usuarios")
        clave_sesion = r.context["abiertas"][0][1].session_key
        r = self.client.post(f"/usuarios/accesos/cerrar/{clave_sesion}/", follow=True)
        self.assertContains(r, "Se cerró la sesión")
        self.assertFalse(Session.objects.filter(session_key=clave_sesion).exists())
        self.assertEqual(Acceso.objects.get(evento=Acceso.SESION_CERRADA).actor, jefa)

        self.client.force_login(self.root)
        self.assertContains(self.client.get("/usuarios/accesos/"), "ajeno", msg_prefix="el superusuario ve todo")
        self.client.force_login(ajeno)
        self.assertEqual(self.client.get("/usuarios/accesos/").status_code, 403)


class FormularioUsuarioTests(Base):
    def test_areas_y_municipios_solo_con_el_rol_que_los_usa(self):
        self.client.force_login(self.root)
        r = self.client.post("/usuarios/nuevo/", self.datos(rol="", rol_licencias=self.grupo(roles.ADMIN_LICENCIAS),
                                                           unidades=[self.riego.pk], municipios=[self.punata.pk]))
        self.assertRedirects(r, "/usuarios/", fetch_redirect_response=False)
        kevin = Usuario.objects.get(username="arojas")
        self.assertFalse(kevin.unidades.exists() or kevin.municipios.exists(), "sin rol de proyectos no aplican")

    def test_la_navegacion_depende_del_rol(self):
        func = self.crear("func", roles.FUNCIONARIO_LICENCIAS)
        self.client.force_login(func)
        r = self.client.get("/licencias/")
        for oculto in ('href="/visor/"', 'href="/reportes/"', 'href="/usuarios/"', 'href="/licencias/configuracion/"'):
            self.assertNotContains(r, oculto)
        self.client.force_login(self.crear("tec", roles.TECNICO, unidades=[self.riego]))
        r = self.client.get("/reportes/")
        self.assertContains(r, 'href="/visor/"')
        self.assertNotContains(r, 'href="/licencias/"')
        self.assertNotContains(r, 'href="/usuarios/"')
        self.client.force_login(self.root)
        self.assertContains(self.client.get("/reportes/"), "Config. licencias")
