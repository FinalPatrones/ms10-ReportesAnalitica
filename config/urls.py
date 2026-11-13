"""Rutas de ms10. inf01 publica ``/api/reportes/*`` y ``/ms10/docs/`` (solo por la IP)."""

from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def salud(_request):
    return JsonResponse({'servicio': 'ms10', 'estado': 'ok'})


urlpatterns = [
    path('salud', salud),
    path('docs/openapi.json', SpectacularAPIView.as_view(), name='openapi'),
    path('docs/', SpectacularSwaggerView.as_view(url_name='openapi'), name='docs'),
    path('', include('reportes.urls')),
]
