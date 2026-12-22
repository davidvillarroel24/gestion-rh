"""Políticas de campos para la API y la PWA de Licencias.

La política se resuelve en el servidor por rol, sede y operación. Si falta un
perfil activo, no se autorizan campos. No depende de las columnas que el usuario
eligió mostrar en la tabla de oficina.
"""

from core import alcance

from .models import COLUMNAS, COLUMNAS_ESCRITURA, ConfiguracionLicencias, PerfilIntercambioLicencias


def perfiles_activos(usuario, sede, operacion):
    if not getattr(usuario, "is_authenticated", False):
        return PerfilIntercambioLicencias.objects.none()
    return PerfilIntercambioLicencias.objects.filter(
        activa=True,
        sede=sede,
        operacion=operacion,
        rol__in=usuario.groups.all(),
    ).distinct()


def operacion_autorizada(usuario, sede, operacion):
    """El administrador de Licencias tiene acceso completo; el funcionario requiere perfil activo."""
    if not getattr(usuario, "is_authenticated", False):
        return False
    if alcance.administra_licencias(usuario):
        return True
    return perfiles_activos(usuario, sede, operacion).exists()


def _columnas_funcionario():
    return set(ConfiguracionLicencias.actual().columnas_funcionario or [])


def columnas_lectura(usuario, sede, operacion):
    """Columnas cuyos valores se pueden serializar para este usuario."""
    if alcance.administra_licencias(usuario):
        return {campo for campo, _ in COLUMNAS}
    techo_funcionario = _columnas_funcionario()
    return set(campo for perfil in perfiles_activos(usuario, sede, operacion)
               for campo in perfil.columnas_lectura if campo in techo_funcionario)


def columnas_escritura(usuario, sede, operacion):
    """Columnas que este usuario puede crear o cambiar en esta operación."""
    if alcance.administra_licencias(usuario):
        return set(COLUMNAS_ESCRITURA)
    techo_funcionario = _columnas_funcionario()
    return set(campo for perfil in perfiles_activos(usuario, sede, operacion)
               for campo in perfil.columnas_escritura
               if campo in techo_funcionario and campo in COLUMNAS_ESCRITURA)
