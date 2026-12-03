import io
import json
import uuid
from datetime import date

import httpx
import respx
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from reportes import mensual
from reportes.evento import leer_evento
from reportes.models import SuscripcionReporteMensual
from reportes.proyecciones import proyectar

from .apoyo import USUARIO, ejecutada, evento

MS01 = 'http://ms01:8080'
MS08 = 'http://ms08:3000'
CABECERAS = {'HTTP_X_USUARIO_ID': str(USUARIO), 'HTTP_X_USUARIO_ROLES': 'INVERSIONISTA'}


def aplicar(datos):
    proyectar(leer_evento(json.dumps(datos)))


class PeriodoTests(TestCase):
    def test_mes_anterior_cerrado(self):
        self.assertEqual(mensual.periodo_anterior(date(2026, 11, 15)),
                         ('2026-10', date(2026, 10, 1), date(2026, 10, 31)))
        # En enero el mes anterior es diciembre del año pasado.
        self.assertEqual(mensual.periodo_anterior(date(2026, 1, 9)),
                         ('2025-12', date(2025, 12, 1), date(2025, 12, 31)))

    def test_mensaje_incluye_totales_y_saludo(self):
        datos = {
            'desde': '2026-10-01', 'hasta': '2026-10-31', 'datosHasta': '2026-11-01T00:00:00+00:00',
            'saldo': {'disponible': '6565.80', 'reservado': '0.00', 'moneda': 'USD'},
            'totales': {'compras': '3464.90', 'ventas': '0.00', 'comisiones': '69.30', 'pygRealizada': '0.00',
                        'depositos': '10000.00', 'retiros': '0.00', 'numeroTransacciones': 1},
        }
        texto = mensual.mensaje(datos, '2026-10', 'Ana')
        self.assertIn('Hola, Ana. Este es el resumen de su actividad en Acciones UD durante octubre de 2026 '
                      '(del 01/10/2026 al 31/10/2026).', texto)
        # Montos como los avisos de ms08 (correo de orden ejecutada).
        self.assertIn('Comisiones pagadas: US$ 69,30', texto)
        self.assertIn('Depósitos: US$ 10.000,00', texto)
        self.assertIn('Saldo disponible: US$ 6.565,80', texto)
        self.assertIn('Datos actualizados hasta el 01/11/2026.', texto)
        # Párrafos separados por una línea en blanco (ms08 los convierte en <p>).
        self.assertEqual(len(texto.split('\n\n')), 4)
        self.assertEqual(mensual.titulo('2026-10'), 'Su reporte mensual de octubre de 2026')
        self.assertEqual(mensual.asunto('2026-10'), 'Acciones UD: Su reporte mensual de octubre de 2026')
        self.assertEqual(mensual.asunto('2025-12'), 'Acciones UD: Su reporte mensual de diciembre de 2025')

    def test_dinero_como_ms08(self):
        self.assertEqual(mensual.dinero('1520.355'), 'US$ 1.520,36')
        self.assertEqual(mensual.dinero('0.5'), 'US$ 0,50')
        self.assertEqual(mensual.dinero('-1234567.8'), '-US$ 1.234.567,80')
        self.assertEqual(mensual.dinero('12', 'EUR'), 'EUR 12,00')
        self.assertEqual(mensual.dinero('x'), 'USD x')


@override_settings(MS01_URL=MS01, MS08_URL=MS08, MS02_URL='http://ms02:8000')
class EndpointSuscripcionTests(TestCase):
    URL = '/reportes/usuario/suscripcion-mensual'

    def test_requiere_sesion(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)

    def test_estado_por_defecto_y_activacion(self):
        r = self.client.get(self.URL, **CABECERAS)
        self.assertEqual((r.status_code, r.json()), (200, {'activo': False, 'ultimoPeriodo': None}))
        r = self.client.put(self.URL, data=json.dumps({'activo': True}), content_type='application/json',
                            **CABECERAS)
        self.assertEqual(r.json()['activo'], True)
        self.assertTrue(SuscripcionReporteMensual.objects.get(usuario_id=USUARIO).activo)
        r = self.client.get(self.URL, **CABECERAS)
        self.assertEqual(r.json(), {'activo': True, 'ultimoPeriodo': None})

    def test_desactivar_y_validacion(self):
        self.client.put(self.URL, data=json.dumps({'activo': True}), content_type='application/json', **CABECERAS)
        r = self.client.put(self.URL, data=json.dumps({'activo': False}), content_type='application/json',
                           **CABECERAS)
        self.assertEqual(r.json()['activo'], False)
        r = self.client.put(self.URL, data=json.dumps({'activo': 'si'}), content_type='application/json',
                           **CABECERAS)
        self.assertEqual((r.status_code, r['Content-Type']), (400, 'application/problem+json'))


@override_settings(MS01_URL=MS01, MS08_URL=MS08, MS02_URL='http://ms02:8000')
class PlanificadorTests(TestCase):
    """Octubre cerrado: una compra el 9-oct; el planificador corre el 1-nov."""

    def setUp(self):
        self.mock = respx.mock(assert_all_called=False)
        self.mock.start()
        self.mock.get(url__regex=r'http://ms02:8000/acciones/.*').mock(
            return_value=httpx.Response(200, json={'sector': 'TECNOLOGIA', 'codigoMercado': 'NASDAQ'}))
        aplicar(evento('SaldoActualizado', ocurrido='2026-10-06T04:30:27Z', usuarioId=str(USUARIO),
                       disponible='6535.10', reservado='0', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='DEPOSITO', monto='10000.00'))
        aplicar(ejecutada(ocurrido='2026-10-09T14:31:02Z'))
        SuscripcionReporteMensual.objects.create(usuario_id=USUARIO, activo=True)

    def tearDown(self):
        self.mock.stop()

    def _contacto(self, **extra):
        cuerpo = {'usuarioId': str(USUARIO), 'nombre': 'Ana', 'correo': 'ana@correo.com',
                  'telefono': '+573001234567', **extra}
        return self.mock.get(f'{MS01}/interno/usuarios/{USUARIO}/contacto').mock(
            return_value=httpx.Response(200, json=cuerpo))

    def test_envia_y_es_idempotente_por_mes(self):
        self._contacto()
        envio = self.mock.post(f'{MS08}/interno/envios').mock(return_value=httpx.Response(202, json={'estado': 'ok'}))
        r = mensual.generar(hoy=date(2026, 11, 1))
        self.assertEqual((r.enviados, r.fallidos, r.sin_contacto), (1, 0, 0))
        cuerpo = json.loads(envio.calls.last.request.content)
        self.assertEqual(cuerpo['canal'], 'correo')
        self.assertEqual(cuerpo['destino'], 'ana@correo.com')
        self.assertEqual(cuerpo['asunto'], 'Acciones UD: Su reporte mensual de octubre de 2026')
        self.assertEqual(cuerpo['titulo'], 'Su reporte mensual de octubre de 2026')
        self.assertEqual(cuerpo['enlace'], '/app/reportes')
        self.assertIn('Comisiones pagadas', cuerpo['mensaje'])
        self.assertLessEqual(len(cuerpo['mensaje']), 1600)  # tope de ms08
        self.assertEqual(SuscripcionReporteMensual.objects.get(usuario_id=USUARIO).ultimo_periodo, '2026-10')
        # Segunda corrida del mismo mes: no reenvía.
        r2 = mensual.generar(hoy=date(2026, 11, 1))
        self.assertEqual(r2.enviados, 0)
        self.assertEqual(envio.call_count, 1)

    def test_sin_actividad_no_envia(self):
        self._contacto()
        envio = self.mock.post(f'{MS08}/interno/envios')
        otro = uuid.uuid4()
        SuscripcionReporteMensual.objects.create(usuario_id=otro, activo=True)
        # Se reporta noviembre (vacío para todos): nadie tuvo actividad ni saldo en ese mes.
        r = mensual.generar(hoy=date(2026, 12, 1))
        self.assertEqual(r.sin_actividad, 2)
        self.assertEqual(r.enviados, 0)
        self.assertFalse(envio.called)

    def test_sin_contacto_se_omite(self):
        self.mock.get(f'{MS01}/interno/usuarios/{USUARIO}/contacto').mock(return_value=httpx.Response(404))
        r = mensual.generar(hoy=date(2026, 11, 1))
        self.assertEqual((r.enviados, r.sin_contacto), (0, 1))
        self.assertEqual(SuscripcionReporteMensual.objects.get(usuario_id=USUARIO).ultimo_periodo, '')

    def test_fallo_de_ms08_no_marca_el_mes(self):
        self._contacto()
        self.mock.post(f'{MS08}/interno/envios').mock(return_value=httpx.Response(502, json={'error': 'x'}))
        r = mensual.generar(hoy=date(2026, 11, 1))
        self.assertEqual((r.enviados, r.fallidos), (0, 1))
        # No se marca el periodo: la próxima corrida lo reintenta.
        self.assertEqual(SuscripcionReporteMensual.objects.get(usuario_id=USUARIO).ultimo_periodo, '')

    def test_inactivo_no_se_procesa(self):
        self._contacto()
        envio = self.mock.post(f'{MS08}/interno/envios')
        SuscripcionReporteMensual.objects.filter(usuario_id=USUARIO).update(activo=False)
        r = mensual.generar(hoy=date(2026, 11, 1))
        self.assertEqual(r.enviados, 0)
        self.assertFalse(envio.called)

    def test_comando_resume_el_resultado(self):
        self._contacto()
        self.mock.post(f'{MS08}/interno/envios').mock(return_value=httpx.Response(202, json={'estado': 'ok'}))
        salida = io.StringIO()
        call_command('generar_reportes_mensuales', '--fecha', '2026-11-01', stdout=salida)
        self.assertIn('1 enviados', salida.getvalue())
        with self.assertRaises(CommandError):
            call_command('generar_reportes_mensuales', '--fecha', 'ayer')
