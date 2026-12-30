"""
Alcance de cada usuario: qué unidades y municipios puede ver.

- Superusuario, Administrador (sin áreas asignadas), Consulta: todo.
- Administrador con áreas asignadas («de área»): solo esas unidades, y solo crea usuarios dentro de ellas.
- Técnico de unidad: solo sus unidades (en cualquier municipio).
- Encargado municipal: solo sus municipios (de cualquier unidad).
- Si tiene varios roles, se suma lo que habilita cada uno.

Toda vista o exportación que liste registros debe pasar por `filtrar()`;
así un encargado municipal nunca ve (ni exporta) datos de otro municipio.
"""

from django.db.models import Q

from territorio.models import Municipio

from . import roles
from .models import Unidad


def nombres_de_roles(usuario):
    if not usuario.is_authenticated:
        return set()
    if not hasattr(usuario, "_roles_cache"):
        usuario._roles_cache = set(usuario.groups.values_list("name", flat=True))
    return usuario._roles_cache


def es_administrador(usuario):
    """Gestiona usuarios y ve las opciones de administración (no basta con «staff»)."""
    return usuario.is_authenticated and (usuario.is_superuser or roles.ADMINISTRADOR in nombres_de_roles(usuario))


ROLES_LICENCIAS = {roles.FUNCIONARIO_LICENCIAS, roles.DIRECTOR_LICENCIAS, roles.ADMIN_LICENCIAS}
ROLES_PROYECTOS = {roles.ADMINISTRADOR, roles.TECNICO, roles.ENCARGADO_MUNICIPAL, roles.CONSULTA}


def ve_licencias(usuario):
    """Licencias ambientales (D32): superusuario y los dos roles de licencias. El Administrador de proyectos no."""
    return usuario.is_authenticated and (usuario.is_superuser or bool(nombres_de_roles(usuario) & ROLES_LICENCIAS))


def administra_licencias(usuario):
    """Ve todas las columnas, la papelera y edita la configuración del módulo."""
    return usuario.is_authenticated and (usuario.is_superuser or roles.ADMIN_LICENCIAS in nombres_de_roles(usuario))


def es_director_licencias(usuario):
    """Director de licencias (D40): solo lectura e informes."""
    return usuario.is_authenticated and roles.DIRECTOR_LICENCIAS in nombres_de_roles(usuario)


def ve_todas_columnas_licencias(usuario):
    """El Administrador y el Director ven todas las columnas; el funcionario, las que le habilitan."""
    return administra_licencias(usuario) or es_director_licencias(usuario)


def unidad_licencias():
    """La unidad del visor dueña de las licencias (settings.LICENCIAS_UNIDAD), o None si no existe."""
    from django.conf import settings

    from core.texto import normalizar
    return Unidad.objects.filter(clave=normalizar(settings.LICENCIAS_UNIDAD)).first()


def ve_licencias_en_mapa(usuario):
    """La capa de licencias del visor (D46): los roles de licencias y quien ve la unidad dueña (Fiscalización),
    por ejemplo Consulta o un Director general con acceso a todas las unidades."""
    if ve_licencias(usuario):
        return True
    unidad = unidad_licencias()
    return bool(unidad and unidades_visibles(usuario).filter(pk=unidad.pk).exists())


def municipios_licencias_en_mapa(usuario):
    """Municipios de las licencias que ve en el mapa; None = todos. El encargado municipal (que ve todas las unidades
    pero solo sus municipios) ve solo las licencias de sus municipios."""
    if ve_licencias(usuario) or ve_todo(usuario) or nombres_de_roles(usuario) & {roles.TECNICO, roles.ADMINISTRADOR}:
        return None
    return municipios_visibles(usuario)


def ve_proyectos(usuario):
    return usuario.is_authenticated and (usuario.is_superuser or bool(nombres_de_roles(usuario) & ROLES_PROYECTOS))


def pagina_inicio(usuario):
    """A dónde va cada usuario al ingresar: los de licencias (sin rol de proyectos) a su tabla, sin mapa;
    el resto al visor, que ya muestra solo su área."""
    from django.urls import reverse

    if ve_licencias(usuario) and not ve_proyectos(usuario):
        return reverse("licencias:inicio")
    return reverse("visor:visor")


def areas_administradas(usuario):
    """Unidades de un Administrador «de área»; None si administra todo (superusuario o Administrador sin áreas)."""
    if usuario.is_superuser or roles.ADMINISTRADOR not in nombres_de_roles(usuario):
        return None
    if not hasattr(usuario, "_areas_cache"):
        usuario._areas_cache = list(usuario.unidades.all())
    return usuario._areas_cache or None


def ve_todo(usuario):
    if not usuario.is_authenticated:
        return False
    nombres = nombres_de_roles(usuario)
    return usuario.is_superuser or roles.CONSULTA in nombres or (
        roles.ADMINISTRADOR in nombres and areas_administradas(usuario) is None)


def unidades_visibles(usuario):
    if ve_todo(usuario) or roles.ENCARGADO_MUNICIPAL in nombres_de_roles(usuario):
        return Unidad.objects.all()
    if nombres_de_roles(usuario) & {roles.TECNICO, roles.ADMINISTRADOR}:
        return usuario.unidades.all()
    return Unidad.objects.none()


def municipios_visibles(usuario):
    if ve_todo(usuario) or nombres_de_roles(usuario) & {roles.TECNICO, roles.ADMINISTRADOR}:
        return Municipio.objects.all()
    if roles.ENCARGADO_MUNICIPAL in nombres_de_roles(usuario):
        return usuario.municipios.all()
    return Municipio.objects.none()


def filtrar(qs, usuario, campo_unidad=None, campo_municipio=None):
    """
    Restringe un queryset al alcance del usuario.

    campo_unidad / campo_municipio: ruta del campo en el modelo, por ejemplo
    filtrar(Proyecto.objects.all(), request.user, "unidad", "municipios").
    Con roles combinados, alcanza con cumplir lo de cualquiera de ellos.
    """
    if ve_todo(usuario):
        return qs
    nombres = nombres_de_roles(usuario)
    condicion = Q(pk__in=[])  # sin un rol con alcance, no ve nada
    if nombres & {roles.TECNICO, roles.ADMINISTRADOR} and campo_unidad:
        condicion |= Q(**{f"{campo_unidad}__in": usuario.unidades.all()})
    if roles.ENCARGADO_MUNICIPAL in nombres and campo_municipio:
        condicion |= Q(**{f"{campo_municipio}__in": usuario.municipios.all()})
    return qs.filter(condicion).distinct()
