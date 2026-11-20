import json
import uuid
from decimal import Decimal
from unittest import mock

import httpx
import respx
from django.test import TestCase, override_settings

from reportes import catalogo
from reportes.consumidor import Consumidor
from reportes.evento import EventoInvalido, leer_evento
from reportes.models import (
    Accion,
    Comision,
    Ejecucion,
    EventoProcesado,
    EventoSuscripcion,
    InteresUsuario,
    MovimientoSaldo,
    Posicion,
    PygRealizada,
    Saldo,
    Usuario,
)
from reportes.proyecciones import proyectar

from .apoyo import OTRO, USUARIO, Canal, Metodo, cuerpo, ejecutada, evento

MS02 = 'http://ms02:8000'


def aplicar(datos):
    return proyectar(leer_evento(json.dumps(datos)))


@override_settings(MS02_URL=MS02)
class ProyeccionesTests(TestCase):
    def setUp(self):
        self.ms02 = respx.mock(assert_all_called=False)
        self.ms02.start()
        self.ms02.get(url__regex=rf'{MS02}/acciones/.*').mock(return_value=httpx.Response(
            200, json={'ticker': 'AAPL', 'empresa': 'Apple Inc.', 'sector': 'TECNOLOGIA', 'codigoMercado': 'NASDAQ'}))

    def tearDown(self):
        self.ms02.stop()

    def test_usuario_registrado_y_sus_roles(self):
        aplicar(evento('UsuarioRegistrado', usuarioId=str(USUARIO), roles=['INVERSIONISTA', 'COMISIONISTA']))
        u = Usuario.objects.get()
        self.assertEqual(sorted(u.roles.values_list('rol', flat=True)), ['COMISIONISTA', 'INVERSIONISTA'])
        aplicar(evento('UsuarioRegistrado', usuarioId=str(USUARIO), roles=[]))
        self.assertEqual(list(u.roles.values_list('rol', flat=True)), ['INVERSIONISTA'])

    def test_un_evento_repetido_no_se_aplica_dos_veces(self):
        datos = ejecutada()
        self.assertTrue(aplicar(datos))
        self.assertFalse(aplicar(datos))
        self.assertEqual(Ejecucion.objects.count(), 1)
        self.assertEqual(EventoProcesado.objects.count(), 1)

    def test_ejecucion_con_sector_de_ms02(self):
        aplicar(ejecutada(cantidad='10', precio='346.49'))
        e = Ejecucion.objects.get()
        self.assertEqual((e.ticker, e.mercado, e.lado), ('AAPL', 'NASDAQ', 'COMPRA'))
        self.assertEqual(e.monto, Decimal('3464.900000'))
        self.assertEqual(Accion.objects.get().sector, 'TECNOLOGIA')

    def test_comision_saldo_portafolio_y_pyg(self):
        orden = str(uuid.uuid4())
        aplicar(evento('ComisionLiquidada', ordenId=orden, usuarioId=str(USUARIO), comisionistaId=None,
                       base='3464.90', porcentaje='2.00', total='69.30', partePlataforma='69.30',
                       parteComisionista='0'))
        aplicar(evento('SaldoActualizado', usuarioId=str(USUARIO), disponible='10000.00', reservado='0',
                       moneda='USD', movimientoId=str(uuid.uuid4()), tipoMovimiento='DEPOSITO', monto='10000.00'))
        aplicar(evento('PortafolioActualizado', usuarioId=str(USUARIO), ticker='AAPL', mercadoCodigo='NASDAQ',
                       cantidad='4', costoPromedio='346.49', ordenId=orden, pygRealizada='12.50'))
        self.assertEqual(Comision.objects.get().total, Decimal('69.30'))
        self.assertEqual(MovimientoSaldo.objects.get().tipo, 'DEPOSITO')
        self.assertEqual(Saldo.objects.get().disponible, Decimal('10000.00'))
        self.assertEqual(Posicion.objects.get().cantidad, Decimal('4'))
        self.assertEqual(PygRealizada.objects.get().resultado, Decimal('12.50'))

    def test_un_saldo_o_posicion_vieja_no_pisa_la_nueva(self):
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-10T00:00:00Z', usuarioId=str(USUARIO),
                       disponible='50', reservado='0', tipoMovimiento='DEPOSITO', monto='50'))
        aplicar(evento('SaldoActualizado', ocurrido='2026-11-09T00:00:00Z', usuarioId=str(USUARIO),
                       disponible='10', reservado='0', tipoMovimiento='DEPOSITO', monto='10'))
        self.assertEqual(Saldo.objects.get().disponible, Decimal('50'))
        self.assertEqual(MovimientoSaldo.objects.count(), 2)
        aplicar(evento('PortafolioActualizado', ocurrido='2026-11-10T00:00:00Z', usuarioId=str(USUARIO),
                       ticker='AAPL', mercadoCodigo='NASDAQ', cantidad='5', costoPromedio='1', ordenId=None))
        aplicar(evento('PortafolioActualizado', ocurrido='2026-11-09T00:00:00Z', usuarioId=str(USUARIO),
                       ticker='AAPL', mercadoCodigo='NASDAQ', cantidad='9', costoPromedio='1', ordenId=None))
        self.assertEqual(Posicion.objects.get().cantidad, Decimal('5'))

    def test_preferencias_reemplazan_los_intereses(self):
        aplicar(evento('PreferenciasActualizadas', usuarioId=str(USUARIO), interesesMercado=['NYSE', 'NASDAQ'],
                       interesesSector=['SALUD']))
        aplicar(evento('PreferenciasActualizadas', usuarioId=str(USUARIO), interesesMercado=['NYSE'],
                       interesesSector=['TECNOLOGIA']))
        self.assertEqual(sorted(InteresUsuario.objects.values_list('tipo', 'codigo')),
                         [('MERCADO', 'NYSE'), ('SECTOR', 'TECNOLOGIA')])

    def test_el_nivel_llega_en_preferencias_aunque_e01_llegue_despues(self):
        aplicar(evento('PreferenciasActualizadas', ocurrido='2026-11-09T10:00:00Z', usuarioId=str(USUARIO),
                       interesesMercado=[], interesesSector=[], nivelExperiencia='PRINCIPIANTE'))
        self.assertEqual(Usuario.objects.get().nivel_experiencia, 'PRINCIPIANTE')
        aplicar(evento('UsuarioRegistrado', ocurrido='2026-11-08T09:00:00Z', usuarioId=str(USUARIO),
                       roles=['INVERSIONISTA']))
        u = Usuario.objects.get()
        self.assertEqual((u.nivel_experiencia, u.registrado_en.day), ('PRINCIPIANTE', 8))
        # Un nivel desconocido o ausente no borra el que había.
        aplicar(evento('PreferenciasActualizadas', usuarioId=str(USUARIO), interesesMercado=[],
                       interesesSector=[], nivelExperiencia='EXPERTO'))
        aplicar(evento('PreferenciasActualizadas', usuarioId=str(USUARIO), interesesMercado=[],
                       interesesSector=[]))
        self.assertEqual(Usuario.objects.get().nivel_experiencia, 'PRINCIPIANTE')
        aplicar(evento('PreferenciasActualizadas', usuarioId=str(USUARIO), interesesMercado=[],
                       interesesSector=[], nivelExperiencia='AVANZADO'))
        self.assertEqual(Usuario.objects.get().nivel_experiencia, 'AVANZADO')

    @override_settings(PRECIO_PLAN={'MENSUAL': '12.00', 'ANUAL': '120.00'})
    def test_suscripciones_marcan_premium_e_ingreso(self):
        aplicar(evento('UsuarioRegistrado', usuarioId=str(USUARIO), roles=['INVERSIONISTA']))
        aplicar(evento('SuscripcionActivada', usuarioId=str(USUARIO), suscripcionId=str(uuid.uuid4()),
                       plan='ANUAL', periodoFin='2027-11-09T00:00:00Z'))
        self.assertEqual(Usuario.objects.get().premium_hasta.year, 2027)
        self.assertEqual(EventoSuscripcion.objects.get().monto, Decimal('120.00'))
        aplicar(evento('SuscripcionCancelada', ocurrido='2026-11-11T00:00:00Z', usuarioId=str(USUARIO),
                       suscripcionId=str(uuid.uuid4()), plan='ANUAL', cancelarAlFinal=False))
        self.assertEqual(Usuario.objects.get().premium_hasta.day, 11)
        aplicar(evento('PagoFallido', usuarioId=str(USUARIO), suscripcionId=str(uuid.uuid4()),
                       pagoId=str(uuid.uuid4()), monto='12.00', moneda='USD', intento=1))
        self.assertEqual(EventoSuscripcion.objects.filter(tipo='PAGO_FALLIDO').get().monto, Decimal('0'))

    def test_eventos_sin_modelo_solo_se_anotan(self):
        self.assertTrue(aplicar(evento('OrdenEstadoCambiado', ordenId=str(uuid.uuid4()), usuarioId=str(OTRO))))
        self.assertEqual(EventoProcesado.objects.get().tipo, 'OrdenEstadoCambiado')


class CatalogoTests(TestCase):
    @override_settings(MS02_URL=MS02)
    @respx.mock
    def test_ms02_caido_deja_sin_sector_y_luego_se_resuelve(self):
        ruta = respx.get(f'{MS02}/acciones/KO').mock(side_effect=httpx.ConnectError('caído'))
        self.assertEqual(catalogo.accion('KO', 'NYSE').sector, catalogo.SIN_SECTOR)
        ruta.mock(return_value=httpx.Response(200, json={'sector': 'CONSUMO', 'codigoMercado': 'NYSE'}))
        self.assertEqual(catalogo.accion('KO').sector, 'CONSUMO')
        self.assertEqual(catalogo.sector_de('KO'), 'CONSUMO')
        self.assertEqual(catalogo.sector_de('NADA'), catalogo.SIN_SECTOR)
        # Ya resuelto: no vuelve a llamar.
        ruta.mock(side_effect=AssertionError('no debía llamar'))
        self.assertEqual(catalogo.accion('KO').sector, 'CONSUMO')

    @override_settings(MS02_URL=MS02)
    @respx.mock
    def test_ms02_404_conserva_lo_guardado(self):
        Accion.objects.create(ticker='ZZ', mercado='NYSE', sector=catalogo.SIN_SECTOR)
        respx.get(f'{MS02}/acciones/ZZ').mock(return_value=httpx.Response(404))
        self.assertEqual(catalogo.accion('ZZ').mercado, 'NYSE')


class EventoTests(TestCase):
    def test_sobres_invalidos(self):
        for malo in (b'no json', b'[]', json.dumps({'tipo': 'X', 'ocurridoEn': '2026-01-01T00:00:00Z'}),
                     json.dumps({'eventId': str(uuid.uuid4()), 'ocurridoEn': '2026-01-01T00:00:00Z'}),
                     json.dumps({'eventId': str(uuid.uuid4()), 'tipo': 'X'}),
                     json.dumps({'eventId': str(uuid.uuid4()), 'tipo': 'X', 'ocurridoEn': 'ayer'})):
            with self.assertRaises(EventoInvalido):
                leer_evento(malo)

    def test_sobre_anidado_y_campos(self):
        e = leer_evento(json.dumps({'eventId': str(uuid.uuid4()), 'tipo': 'X', 'ocurridoEn': '2026-01-01T00:00:00Z',
                                    'datos': {'monto': 'abc', 'usuarioId': 'no', 'lista': 'x'}}))
        with self.assertRaises(EventoInvalido):
            e.decimal('monto')
        with self.assertRaises(EventoInvalido):
            e.decimal('falta')
        with self.assertRaises(EventoInvalido):
            e.uuid('usuarioId')
        with self.assertRaises(EventoInvalido):
            e.lista('lista')
        self.assertIsNone(e.uuid('nada', obligatorio=False))
        self.assertEqual(e.texto('nada', 'd'), 'd')


@override_settings(MS02_URL=MS02)
class ConsumidorTests(TestCase):
    def test_ack_despues_de_proyectar_y_dlq_si_es_invalido(self):
        canal = Canal()
        consumidor = Consumidor(espera_error=0)
        consumidor.procesar(canal, Metodo(), None, cuerpo('UsuarioRegistrado', usuarioId=str(USUARIO)))
        self.assertEqual(canal.acks, [7])
        consumidor.procesar(canal, Metodo(), None, b'{}')
        consumidor.procesar(canal, Metodo(), None, cuerpo('SaldoActualizado', usuarioId='x'))
        self.assertEqual(canal.nacks, [(7, False), (7, False)])

    def test_error_temporal_reencola(self):
        canal = Canal()
        with mock.patch('reportes.consumidor.proyectar', side_effect=RuntimeError('db01 caída')):
            Consumidor(espera_error=0).procesar(canal, Metodo(), None, cuerpo('UsuarioRegistrado',
                                                                               usuarioId=str(USUARIO)))
        self.assertEqual(canal.nacks, [(7, True)])
