import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from reportes import junta
from reportes.management.commands import sembrar_junta
from reportes.models import (
    Accion,
    Comision,
    Ejecucion,
    EventoSuscripcion,
    InteresUsuario,
    MovimientoSaldo,
    Usuario,
    UsuarioRol,
)

AHORA = datetime(2026, 11, 12, 3, 0, tzinfo=UTC)
JUNTA = {'HTTP_X_USUARIO_ID': str(uuid.uuid4()), 'HTTP_X_USUARIO_ROLES': 'JUNTA_DIRECTIVA'}


class Reloj(datetime):
    @classmethod
    def now(cls, tz=None):
        return AHORA


INVERSIONISTA = {'HTTP_X_USUARIO_ID': str(uuid.uuid4()), 'HTTP_X_USUARIO_ROLES': 'INVERSIONISTA,ADMINISTRADOR'}


def fecha(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def usuario(registrado, roles=('INVERSIONISTA',), premium_hasta=None, sembrado=False):
    u = Usuario.objects.create(usuario_id=uuid.uuid4(), registrado_en=fecha(registrado), premium_hasta=premium_hasta,
                               sembrado=sembrado)
    for rol in roles:
        UsuarioRol.objects.create(usuario=u, rol=rol)
    return u


def ejecucion(u, cuando, ticker='AAPL', mercado='NASDAQ', cantidad='10', precio='100', comision='20'):
    orden = uuid.uuid4()
    Ejecucion.objects.create(ejecucion_id=str(uuid.uuid4()), orden_id=orden, usuario_id=u.usuario_id, mercado=mercado,
                             ticker=ticker, lado='COMPRA', cantidad=Decimal(cantidad), precio=Decimal(precio),
                             ejecutada_en=fecha(cuando), sembrado=u.sembrado)
    Comision.objects.create(event_id=uuid.uuid4(), orden_id=orden, usuario_id=u.usuario_id, base=Decimal('1000'),
                            porcentaje=Decimal('2'), total=Decimal(comision), parte_plataforma=Decimal(comision),
                            parte_comisionista=Decimal('0'), ocurrido_en=fecha(cuando), sembrado=u.sembrado)


class TrimestresTests(TestCase):
    def test_ultimos_trimestres_del_mas_viejo_al_actual(self):
        self.assertEqual([t[0] for t in junta.trimestres(3, AHORA)], ['2026-T2', '2026-T3', '2026-T4'])
        self.assertEqual([t[0] for t in junta.trimestres(2, fecha('2026-02-01'))], ['2025-T4', '2026-T1'])
        _, inicio, fin = junta.trimestres(1, AHORA)[0]
        self.assertEqual((inicio.month, fin.year, fin.month), (10, 2027, 1))


class DashboardTests(TestCase):
    def setUp(self):
        Accion.objects.create(ticker='AAPL', mercado='NASDAQ', sector='TECNOLOGIA')
        Accion.objects.create(ticker='KO', mercado='NYSE', sector='CONSUMO')
        self.ana = usuario('2026-05-10', premium_hasta=fecha('2027-01-01'))
        self.beto = usuario('2026-08-01', roles=('INVERSIONISTA', 'COMISIONISTA'))
        self.caro = usuario('2026-10-20')
        ejecucion(self.ana, '2026-05-15', cantidad='10', precio='100', comision='20')   # T2: 1.000
        ejecucion(self.ana, '2026-08-15', cantidad='20', precio='100', comision='40')   # T3: 2.000
        ejecucion(self.beto, '2026-08-20', ticker='KO', mercado='NYSE', cantidad='10', precio='50', comision='10')
        ejecucion(self.caro, '2026-10-25', cantidad='5', precio='200', comision='20')   # T4: 1.000
        MovimientoSaldo.objects.create(movimiento_id=uuid.uuid4(), usuario_id=self.beto.usuario_id, tipo='DEPOSITO',
                                       monto=Decimal('500'), ocurrido_en=fecha('2026-10-02'))
        EventoSuscripcion.objects.create(event_id=uuid.uuid4(), usuario_id=self.ana.usuario_id, tipo='ACTIVADA',
                                         plan='ANUAL', monto=Decimal('99.00'), ocurrido_en=fecha('2026-08-01'))
        InteresUsuario.objects.create(usuario_id=self.ana.usuario_id, tipo='SECTOR', codigo='SALUD',
                                      desde=fecha('2026-05-10'))
        InteresUsuario.objects.create(usuario_id=self.caro.usuario_id, tipo='SECTOR', codigo='SALUD',
                                      desde=fecha('2026-10-20'))

    def test_metricas_por_trimestre_con_datos_conocidos(self):
        t2, t3, t4 = junta.dashboard(3, ahora=AHORA)['trimestres']
        self.assertEqual((t2['trimestre'], t2['desde'], t2['hasta']), ('2026-T2', '2026-04-01', '2026-06-30'))
        self.assertEqual((t2['usuariosRegistrados'], t2['usuariosNuevos'], t2['usuariosActivos']), (1, 1, 1))
        self.assertEqual((t3['usuariosRegistrados'], t3['usuariosActivos'], t3['transacciones']), (2, 2, 2))
        self.assertEqual(t3['volumen'], '2500.00')
        self.assertEqual(t3['ingresos'], {'comisiones': '50.00', 'suscripciones': '99.00', 'total': '149.00'})
        self.assertEqual(t3['porMercado'], [
            {'mercado': 'NASDAQ', 'transacciones': 1, 'volumen': '2000.00', 'comisiones': '40.00'},
            {'mercado': 'NYSE', 'transacciones': 1, 'volumen': '500.00', 'comisiones': '10.00'}])
        self.assertEqual([s['sector'] for s in t3['porSector']], ['TECNOLOGIA', 'CONSUMO'])
        self.assertEqual(t3['variacionVolumenPct'], 150.0)
        self.assertIsNone(t2['variacionVolumenPct'])
        # T4: caro operó y beto solo depositó; ambos activos.
        self.assertEqual((t4['usuariosRegistrados'], t4['usuariosNuevos'], t4['usuariosActivos']), (3, 1, 2))
        self.assertEqual(t4['variacionActivosPct'], 0.0)
        self.assertEqual(t4['tiposUsuario'], {'premium': 1, 'basico': 2,
                                              'porRol': {'INVERSIONISTA': 3, 'COMISIONISTA': 1}})
        self.assertEqual(t4['intereses']['sectores'], [{'codigo': 'SALUD', 'usuarios': 2}])
        self.assertEqual(t2['intereses']['sectores'], [{'codigo': 'SALUD', 'usuarios': 1}])

    def test_sembrados_se_incluyen_y_se_pueden_excluir(self):
        falso = usuario('2026-10-05', sembrado=True)
        ejecucion(falso, '2026-10-06', cantidad='1', precio='10', comision='1')
        con = junta.dashboard(1, ahora=AHORA)
        sin = junta.dashboard(1, incluir_sembrados=False, ahora=AHORA)
        self.assertTrue(con['incluyeSembrados'])
        self.assertFalse(sin['incluyeSembrados'])
        self.assertEqual(con['trimestres'][0]['transacciones'] - sin['trimestres'][0]['transacciones'], 1)

    def test_permisos_y_parametros(self):
        url = '/reportes/junta/dashboard'
        self.assertEqual(self.client.get(url).status_code, 401)
        with self.assertLogs('reportes.acceso', 'WARNING') as registro:
            r = self.client.get(url, **INVERSIONISTA)
        self.assertEqual(r.status_code, 403)
        self.assertIn('sin rol JUNTA_DIRECTIVA', registro.output[0])
        for malo in ('0', '9', 'tres'):
            self.assertEqual(self.client.get(url, {'trimestres': malo}, **JUNTA).status_code, 400)
        with mock.patch('reportes.junta.datetime', Reloj):
            r = self.client.get(url, {'trimestres': '3', 'sembrados': 'false'}, **JUNTA)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t['trimestre'] for t in r.json()['trimestres']], ['2026-T2', '2026-T3', '2026-T4'])


class SembrarTests(TestCase):
    def test_siembra_tres_trimestres_sin_duplicar_y_borra(self):
        with mock.patch('reportes.management.commands.sembrar_junta.datetime', Reloj):
            salida = io.StringIO()
            call_command('sembrar_junta', stdout=salida)
            self.assertIn('Sembrados 126 usuarios', salida.getvalue())
            call_command('sembrar_junta', stdout=salida)
            self.assertIn('Ya hay datos sembrados', salida.getvalue())
            self.assertEqual(Usuario.objects.filter(sembrado=True).count(), 126)
            datos = junta.dashboard(3, ahora=AHORA)
            nuevos = [t['usuariosNuevos'] for t in datos['trimestres']]
            self.assertEqual(nuevos, list(sembrar_junta.NUEVOS))
            self.assertTrue(all(t['transacciones'] > 0 and Decimal(t['ingresos']['total']) > 0
                                for t in datos['trimestres']))
            call_command('sembrar_junta', '--rehacer', stdout=salida)
            self.assertEqual(Usuario.objects.filter(sembrado=True).count(), 126)
            call_command('sembrar_junta', '--borrar', stdout=salida)
        self.assertFalse(Usuario.objects.filter(sembrado=True).exists())
        self.assertFalse(Ejecucion.objects.filter(sembrado=True).exists())
