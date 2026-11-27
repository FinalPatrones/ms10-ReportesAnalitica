"""Endpoints de ms10. inf01 publica ``/api/reportes/*`` → ``/reportes/*``."""

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from . import junta, usuario
from .acceso import denegado, problema, sesion, sin_sesion
from .models import SuscripcionReporteMensual

PROBLEMA = OpenApiResponse(OpenApiTypes.OBJECT, description='Error RFC 9457 (application/problem+json)')
EJEMPLO_RESUMEN = {
    'usuarioId': '0b6e2f7c-5a1d-4c3e-8f90-2d7a6b1c9e34', 'desde': '2026-10-01', 'hasta': '2026-11-12',
    'datosHasta': '2026-11-12T03:10:00+00:00',
    'saldo': {'disponible': '6565.80', 'reservado': '0.00', 'moneda': 'USD'},
    'posiciones': [{'ticker': 'AAPL', 'mercadoCodigo': 'NASDAQ', 'sector': 'TECNOLOGIA', 'cantidad': '10',
                    'costoPromedio': '346.49', 'costoTotal': '3464.90'}],
    'transacciones': [{'ordenId': 'c3a1…', 'ejecutadaEn': '2026-11-09T14:31:02+00:00', 'ticker': 'AAPL',
                       'mercadoCodigo': 'NASDAQ', 'lado': 'COMPRA', 'cantidad': '10', 'precio': '346.49',
                       'monto': '3464.90'}],
    'comisiones': [{'ordenId': 'c3a1…', 'ocurridoEn': '2026-11-09T14:31:03+00:00', 'ticker': 'AAPL',
                    'base': '3464.90', 'porcentaje': '2.00', 'total': '69.30'}],
    'movimientos': [{'ocurridoEn': '2026-11-06T04:30:27+00:00', 'tipo': 'DEPOSITO', 'monto': '10000.00'}],
    'pygRealizada': [],
    'totales': {'compras': '3464.90', 'ventas': '0.00', 'comisiones': '69.30', 'pygRealizada': '0.00',
                'depositos': '10000.00', 'retiros': '0.00', 'numeroTransacciones': 1},
}


class ResumenUsuario(APIView):
    @extend_schema(
        tags=['Reporte del usuario'],
        summary='Reporte del usuario (JSON o CSV)',
        description=(
            'Ganancias y pérdidas realizadas, activos actuales, transacciones, comisiones y depósitos/retiros '
            'del periodo (HU-54 · RF-30 · CU-18). `datosHasta` dice hasta qué evento está al día. '
            'Con `formato=csv` descarga un CSV para Excel (UTF-8 con BOM, separador `;`, coma decimal).'),
        parameters=[
            OpenApiParameter('desde', OpenApiTypes.DATE, description='Inicio (incluido). Por defecto, hace 90 días.'),
            OpenApiParameter('hasta', OpenApiTypes.DATE, description='Fin (incluido). Por defecto, hoy.'),
            OpenApiParameter('formato', OpenApiTypes.STR, enum=['json', 'csv'], description='json (defecto) o csv'),
        ],
        responses={200: OpenApiResponse(OpenApiTypes.OBJECT, examples=[OpenApiExample('Reporte',
                                                                                     EJEMPLO_RESUMEN)]),
                   400: PROBLEMA, 401: PROBLEMA},
    )
    def get(self, request):
        s = sesion(request)
        if s is None:
            return sin_sesion()
        try:
            desde, hasta = usuario.periodo(request.query_params.get('desde'), request.query_params.get('hasta'))
        except usuario.PeriodoInvalido as exc:
            return problema(400, 'Periodo inválido', str(exc))
        datos = usuario.reporte(s.usuario_id, desde, hasta)
        if request.query_params.get('formato') == 'csv':
            respuesta = HttpResponse(usuario.a_csv(datos), content_type='text/csv; charset=utf-8')
            respuesta['Content-Disposition'] = (
                f'attachment; filename="reporte-acciones-ud-{desde.isoformat()}-{hasta.isoformat()}.csv"')
            respuesta['Cache-Control'] = 'no-store'
            return respuesta
        return Response(datos, headers={'Cache-Control': 'no-store'})


class SuscripcionMensual(APIView):
    @extend_schema(
        tags=['Reporte del usuario'],
        summary='Estado del reporte mensual automático',
        description=(
            'Indica si el usuario activó el envío mensual de su reporte (HU-57 · RF-30 · CU-18). '
            'El planificador de ms10 lo genera cada mes y lo notifica por correo (ms08).'),
        responses={200: OpenApiResponse(OpenApiTypes.OBJECT, examples=[OpenApiExample(
            'Estado', {'activo': True, 'ultimoPeriodo': '2026-10'})]), 401: PROBLEMA},
    )
    def get(self, request):
        s = sesion(request)
        if s is None:
            return sin_sesion()
        sub = SuscripcionReporteMensual.objects.filter(usuario_id=s.usuario_id).first()
        return Response(_estado(sub), headers={'Cache-Control': 'no-store'})

    @extend_schema(
        tags=['Reporte del usuario'],
        summary='Activar o desactivar el reporte mensual automático',
        description='Cuerpo `{ "activo": true|false }`. Al activarlo, el próximo cierre de mes recibe el reporte.',
        request=OpenApiTypes.OBJECT,
        responses={200: OpenApiTypes.OBJECT, 400: PROBLEMA, 401: PROBLEMA},
    )
    def put(self, request):
        s = sesion(request)
        if s is None:
            return sin_sesion()
        activo = request.data.get('activo')
        if not isinstance(activo, bool):
            return problema(400, 'Dato inválido', 'activo debe ser true o false')
        sub, _ = SuscripcionReporteMensual.objects.update_or_create(
            usuario_id=s.usuario_id, defaults={'activo': activo})
        return Response(_estado(sub), headers={'Cache-Control': 'no-store'})


def _estado(sub):
    if sub is None:
        return {'activo': False, 'ultimoPeriodo': None}
    return {'activo': sub.activo, 'ultimoPeriodo': sub.ultimo_periodo or None}


ROL_JUNTA = 'JUNTA_DIRECTIVA'


class DashboardJunta(APIView):
    @extend_schema(
        tags=['Junta directiva'],
        summary='Dashboard ejecutivo de la junta',
        description=(
            'Por trimestre (del más viejo al actual): usuarios registrados, nuevos y activos; transacciones y '
            'volumen; ingresos por fuente (usuarios solos, con comisionista y suscripciones) y por mercado; '
            'usuarios, transacciones y volumen por mercado y sector; tipos de usuario (premium/básico, roles, nivel '
            'bursátil, con comisionista) con transacciones por mercado de cada grupo; intereses de todos y de los '
            'nuevos; variación frente al trimestre anterior (HU-55 · RF-21 · CU-09 · escenario 9). Con '
            '`formato=csv` descarga la exportación (UI-JUN-02). Solo el rol JUNTA_DIRECTIVA; el intento denegado '
            'queda en el log. `incluyeSembrados` avisa si hay datos de demostración (`sembrar_junta`).'),
        parameters=[
            OpenApiParameter('trimestres', OpenApiTypes.INT, description='Cuántos trimestres (1 a 8). Por defecto 3.'),
            OpenApiParameter('sembrados', OpenApiTypes.BOOL,
                             description='Incluir los datos de demostración (por defecto true).'),
            OpenApiParameter('formato', OpenApiTypes.STR, enum=['json', 'csv'],
                             description='json (defecto) o csv: exportación para Excel (UI-JUN-02).'),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: PROBLEMA, 401: PROBLEMA, 403: PROBLEMA},
    )
    def get(self, request):
        s = sesion(request)
        if s is None:
            return sin_sesion()
        if ROL_JUNTA not in s.roles:
            return denegado(request, s, ROL_JUNTA)
        try:
            n = int(request.query_params.get('trimestres', '3'))
        except ValueError:
            n = 0
        if not 1 <= n <= junta.TRIMESTRES_MAXIMOS:
            return problema(400, 'Parámetro inválido', f'trimestres debe estar entre 1 y {junta.TRIMESTRES_MAXIMOS}')
        incluir = request.query_params.get('sembrados', 'true').lower() != 'false'
        datos = junta.dashboard(n, incluir)
        if request.query_params.get('formato') == 'csv':
            respuesta = HttpResponse(junta.a_csv(datos), content_type='text/csv; charset=utf-8')
            respuesta['Content-Disposition'] = (
                f'attachment; filename="dashboard-junta-acciones-ud-{datos["trimestres"][-1]["trimestre"]}.csv"')
            respuesta['Cache-Control'] = 'no-store'
            return respuesta
        return Response(datos, headers={'Cache-Control': 'no-store'})
