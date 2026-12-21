"""Políticas de campos para la API y la PWA de Licencias.

La política se resuelve en el servidor por rol, sede y operación. Si falta un
perfil activo, no se autorizan campos. No depende de las columnas que el usuario
eligió mostrar en la tabla de oficina.
"""

from .models import PerfilIntercambioLicencias


def perfiles_activos(usuario, sede, operacion):
    if not getattr(usuario, "is_authenticated", False):
        return PerfilIntercambioLicencias.objects.none()
    return PerfilIntercambioLicencias.objects.filter(
        activa=True,
        sede=sede,
        operacion=operacion,
        rol__in=usuario.groups.all(),
    ).distinct()


def columnas_lectura(usuario, sede, operacion):
    """Columnas cuyos valores se pueden serializar para este usuario."""
    return set(campo for perfil in perfiles_activos(usuario, sede, operacion)
               for campo in perfil.columnas_lectura)


def columnas_escritura(usuario, sede, operacion):
    """Columnas que este usuario puede crear o cambiar en esta operación."""
    return set(campo for perfil in perfiles_activos(usuario, sede, operacion)
               for campo in perfil.columnas_escritura)
