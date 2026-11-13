import csv
import io
import json
import uuid
from datetime import date

import httpx
import respx
from django.test import TestCase, override_settings

from reportes import usuario
from reportes.evento import leer_evento
from reportes.models import Ejecucion
from reportes.proyecciones import proyectar

from .apoyo import OTRO, USUARIO, ejecutada, evento

MS02 = 'http://ms02:8000'
CABECERAS = {'HTTP_X_USUARIO_ID': str(USUARIO), 'HTTP_X_USUARIO_ROLES': 'INVERSIONISTA'}


def aplicar(datos):
    proyectar(leer_evento(json.dumps(datos)))


@override_settings(MS02_URL=MS02)
class ReporteUsuarioTests(TestCase):
    """Escenario real del 9-nov: depósito de 10.000, compra de 10 AAPL, comisión del 2 %."""

    def setUp(self):
        self.ms02 = respx.mock(assert_all_called=False)
        self.ms02.start()
        self.ms02.get(url__regex=rf'{MS02}/acciones/.*').mock(return_value=httpx.Response(
            200, json={'sector': 'TECNOLOGIA', 'codigoMercado': 'NASDAQ'}))
        orden = str(uuid.uuid4())
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-06T04:30:27Z', usuarioId=str(USUARIO),
                       disponible='10000.00', reservado='0', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='DEPOSITO', monto='10000.00'))
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-09T14:31:00Z', usuarioId=str(USUARIO),
                       disponible='6535.10', reservado='3464.90', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='RESERVA', monto='-3464.90', ordenId=orden))
        aplicar(ejecutada(orden=orden))
        aplicar(evento('ComisionLiquidada', ocurrido='2026-11-09T14:31:03Z', ordenId=orden,
                       usuarioId=str(USUARIO), base='3464.90', porcentaje='2.00', total='69.30',
                       partePlataforma='69.30', parteComisionista='0'))
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-09T14:31:04Z', usuarioId=str(USUARIO),
                       disponible='6565.80', reservado='0', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='COMPRA', monto='-3464.90', ordenId=orden))
        aplicar(evento('PortafolioActualizado', ocurrido='2026-11-09T14:31:04Z', usuarioId=str(USUARIO),
                       ticker='AAPL', mercadoCodigo='NASDAQ', cantidad='10', costoPromedio='346.49', ordenId=orden))
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-12T01:52:35Z', usuarioId=str(USUARIO),
                       disponible='6565.80', reservado='0', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='REVERSO_DEPOSITO', monto='-10000.00'))
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-08T23:57:16Z', usuarioId=str(USUARIO),
                       disponible='10100', reservado='0', movimientoId=str(uuid.uuid4()),
                       tipoMovimiento='DEPOSITO', monto='10100.00'))
        # Otro usuario: no aparece.
        aplicar(ejecutada(usuario=OTRO))

    def tearDown(self):
        self.ms02.stop()

    def test_cuadra_con_el_portafolio_de_ms06(self):
        datos = usuario.reporte(USUARIO, date(2026, 11, 1), date(2026, 11, 12))
        t = datos['totales']
        self.assertEqual((t['compras'], t['ventas'], t['comisiones'], t['numeroTransacciones']),
                         ('3464.90', '0.00', '69.30', 1))
        self.assertEqual((t['depositos'], t['retiros']), ('10100.00', '0.00'))  # 10.000 + 10.100 − 10.000
        self.assertEqual(datos['saldo'], {'disponible': '6565.80', 'reservado': '0.00', 'moneda': 'USD'})
        self.assertEqual(datos['posiciones'][0]['costoTotal'], '3464.90')
        self.assertEqual(datos['posiciones'][0]['sector'], 'TECNOLOGIA')
        self.assertEqual(datos['comisiones'][0]['ticker'], 'AAPL')
        self.assertEqual([m['tipo'] for m in datos['movimientos']], ['DEPOSITO', 'DEPOSITO', 'REVERSO_DEPOSITO'])
        self.assertTrue(datos['datosHasta'].startswith('2026-11-12T01:52:35'))

    def test_el_periodo_filtra(self):
        datos = usuario.reporte(USUARIO, date(2026, 11, 10), date(2026, 11, 12))
        self.assertEqual(datos['totales']['numeroTransacciones'], 0)
        self.assertEqual(len(datos['posiciones']), 1)  # los activos son los actuales

    def test_no_incluye_datos_sembrados(self):
        Ejecucion.objects.filter(usuario_id=USUARIO).update(sembrado=True)
        self.assertEqual(usuario.reporte(USUARIO, date(2026, 11, 1), date(2026, 11, 12))['transacciones'], [])

    def test_csv_para_excel(self):
        texto = usuario.a_csv(usuario.reporte(USUARIO, date(2026, 11, 1), date(2026, 11, 12)))
        self.assertTrue(texto.startswith('﻿'))
        filas = list(csv.reader(io.StringIO(texto.lstrip('﻿')), delimiter=';'))
        self.assertIn(['Compras', '3464,90'], filas)
        self.assertIn(['Comisiones pagadas', '69,30'], filas)
        self.assertEqual(filas[3][0], 'Datos actualizados hasta')
        self.assertTrue(any(f[:1] == ['Transacciones'] for f in filas))

    def test_periodos(self):
        hoy = date(2026, 11, 12)
        self.assertEqual(usuario.periodo(None, None, hoy=hoy), (date(2026, 8, 14), hoy))
        for desde, hasta in (('2026-11-12', '2026-11-01'), ('ayer', None), ('2020-01-01', '2026-01-01')):
            with self.assertRaises(usuario.PeriodoInvalido):
                usuario.periodo(desde, hasta, hoy=hoy)

    def test_endpoint_json_csv_y_errores(self):
        url = '/reportes/usuario/resumen'
        self.assertEqual(self.client.get(url).status_code, 401)
        r = self.client.get(url, {'desde': '2026-11-12', 'hasta': '2026-11-01'}, **CABECERAS)
        self.assertEqual((r.status_code, r['Content-Type']), (400, 'application/problem+json'))
        r = self.client.get(url, {'desde': '2026-11-01', 'hasta': '2026-11-12'}, **CABECERAS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['totales']['comisiones'], '69.30')
        self.assertEqual(r['Cache-Control'], 'no-store')
        r = self.client.get(url, {'desde': '2026-11-01', 'hasta': '2026-11-12', 'formato': 'csv'}, **CABECERAS)
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('reporte-acciones-ud-2026-11-01-2026-11-12.csv', r['Content-Disposition'])
        self.assertIn('3464,90', r.content.decode('utf-8-sig'))

    def test_sin_eventos(self):
        datos = usuario.reporte(uuid.uuid4(), date(2026, 11, 1), date(2026, 11, 12))
        self.assertIsNone(datos['saldo'])
        self.assertIn('Datos actualizados hasta', usuario.a_csv({**datos, 'datosHasta': None}))


class DocsYSaludTests(TestCase):
    def test_openapi_salud_y_prefijo(self):
        self.assertEqual(self.client.get('/salud').json()['estado'], 'ok')
        r = self.client.get('/docs/openapi.json')
        self.assertEqual(r.status_code, 200)
        self.assertIn('/reportes/usuario/resumen', r.content.decode())
        r = self.client.get('/docs/', HTTP_X_FORWARDED_PREFIX='/ms10')
        self.assertIn('/ms10/docs/openapi.json', r.content.decode())
        r = self.client.get('/docs/', HTTP_X_FORWARDED_PREFIX='/../x')
        self.assertNotIn('/../x', r.content.decode())
