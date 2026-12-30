from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def visor(request):
    # Los roles de licencias también entran (D46, antes iban a su tabla «sin mapa», D31): ven la capa de licencias.
    return render(request, "visor/visor.html")
