from . import alcance


def roles(request):
    """Disponible en todas las plantillas: qué módulos y opciones de administración ve el usuario."""
    u = request.user
    return {"es_administrador": alcance.es_administrador(u), "ve_licencias": alcance.ve_licencias(u),
            "ve_proyectos": alcance.ve_proyectos(u), "administra_licencias": alcance.administra_licencias(u),
            # Se calcula solo si la plantilla lo usa (la plantilla llama a la función), y queda en caché unos minutos.
            "alertas_licencias": _contador_licencias if alcance.ve_licencias(u) else None}


def _contador_licencias():
    from licencias.alertas import contador

    return contador()
