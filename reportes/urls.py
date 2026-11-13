from django.urls import path

from . import views

urlpatterns = [
    path('reportes/usuario/resumen', views.ResumenUsuario.as_view(), name='reporte-usuario'),
]
