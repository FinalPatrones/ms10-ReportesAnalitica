"""Reporte del usuario (HU-54 · RF-30 · CU-18): P&G realizada, activos, transacciones,
comisiones y movimientos de dinero de un periodo, en JSON o CSV.

Todo sale de los modelos de lectura de bd_reportes. ``datosHasta`` es el ``ocurridoEn``
del último evento proyectado: el reporte dice hasta qué momento está al día.

CSV pensado para Excel en español: UTF-8 con BOM, separador ``;`` y coma decimal.
"""

import csv
import io
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Max

from .catalogo import SIN_SECTOR
from .models import Accion, Comision, Ejecucion, EventoProcesado, MovimientoSaldo, Posicion, PygRealizada, Saldo

CERO = Decimal('0')
DIAS_POR_DEFECTO = 90
DIAS_MAXIMOS = 731
MOVIMIENTOS_DINERO = ('DEPOSITO', 'RETIRO', 'REVERSO_DEPOSITO', 'REVERSO_RETIRO')


class PeriodoInvalido(ValueError):
    pass


def periodo(desde_txt, hasta_txt, hoy=None):
    """``(desde, hasta)`` como fechas; por defecto los últimos 90 días."""
    hoy = hoy or datetime.now(UTC).date()
    try:
        hasta = date.fromisoformat(hasta_txt) if hasta_txt else hoy
        desde = date.fromisoformat(desde_txt) if desde_txt else hasta - timedelta(days=DIAS_POR_DEFECTO)
    except ValueError as exc:
        raise PeriodoInvalido('desde y hasta deben tener el formato AAAA-MM-DD') from exc
    if desde > hasta:
        raise PeriodoInvalido('desde no puede ser posterior a hasta')
    if (hasta - desde).days > DIAS_MAXIMOS:
        raise PeriodoInvalido('el periodo no puede superar dos años')
    return desde, hasta


def _rango(desde, hasta):
    return (datetime.combine(desde, time.min, UTC), datetime.combine(hasta + timedelta(days=1), time.min, UTC))


def datos_hasta():
    return EventoProcesado.objects.aggregate(m=Max('ocurrido_en'))['m']


def _dinero(valor):
    return format(Decimal(valor).quantize(Decimal('0.01')), 'f')


def _cantidad(valor):
    return format(Decimal(valor).normalize(), 'f')


def reporte(usuario_id, desde, hasta):
    inicio, fin = _rango(desde, hasta)
    sectores = dict(Accion.objects.values_list('ticker', 'sector'))

    ejecuciones = list(Ejecucion.objects.filter(usuario_id=usuario_id, sembrado=False,
                                                ejecutada_en__gte=inicio, ejecutada_en__lt=fin)
                       .order_by('ejecutada_en'))
    ticker_de_orden = dict(Ejecucion.objects.filter(usuario_id=usuario_id).values_list('orden_id', 'ticker'))
    comisiones = list(Comision.objects.filter(usuario_id=usuario_id, sembrado=False,
                                              ocurrido_en__gte=inicio, ocurrido_en__lt=fin).order_by('ocurrido_en'))
    movimientos = list(MovimientoSaldo.objects.filter(usuario_id=usuario_id, tipo__in=MOVIMIENTOS_DINERO,
                                                      ocurrido_en__gte=inicio, ocurrido_en__lt=fin)
                       .order_by('ocurrido_en'))
    pyg = list(PygRealizada.objects.filter(usuario_id=usuario_id, ocurrido_en__gte=inicio, ocurrido_en__lt=fin)
               .order_by('ocurrido_en'))
    posiciones = list(Posicion.objects.filter(usuario_id=usuario_id, cantidad__gt=0).order_by('ticker'))
    saldo = Saldo.objects.filter(usuario_id=usuario_id).first()

    def suma(filas, campo, condicion=lambda _f: True):
        return sum((getattr(f, campo) for f in filas if condicion(f)), CERO)

    compras = suma(ejecuciones, 'monto', lambda e: e.lado == 'COMPRA')
    ventas = suma(ejecuciones, 'monto', lambda e: e.lado == 'VENTA')
    ultimo = datos_hasta()
    return {
        'usuarioId': str(usuario_id),
        'desde': desde.isoformat(),
        'hasta': hasta.isoformat(),
        'datosHasta': ultimo.isoformat() if ultimo else None,
        'saldo': None if saldo is None else {
            'disponible': _dinero(saldo.disponible), 'reservado': _dinero(saldo.reservado), 'moneda': saldo.moneda},
        'posiciones': [{
            'ticker': p.ticker, 'mercadoCodigo': p.mercado, 'sector': sectores.get(p.ticker, SIN_SECTOR),
            'cantidad': _cantidad(p.cantidad), 'costoPromedio': _dinero(p.costo_promedio),
            'costoTotal': _dinero(p.cantidad * p.costo_promedio)} for p in posiciones],
        'transacciones': [{
            'ordenId': str(e.orden_id), 'ejecutadaEn': e.ejecutada_en.isoformat(), 'ticker': e.ticker,
            'mercadoCodigo': e.mercado, 'lado': e.lado, 'cantidad': _cantidad(e.cantidad),
            'precio': _dinero(e.precio), 'monto': _dinero(e.monto)} for e in ejecuciones],
        'comisiones': [{
            'ordenId': str(c.orden_id), 'ocurridoEn': c.ocurrido_en.isoformat(),
            'ticker': ticker_de_orden.get(c.orden_id, ''), 'base': _dinero(c.base),
            'porcentaje': _dinero(c.porcentaje), 'total': _dinero(c.total)} for c in comisiones],
        'movimientos': [{
            'ocurridoEn': m.ocurrido_en.isoformat(), 'tipo': m.tipo, 'monto': _dinero(m.monto)} for m in movimientos],
        'pygRealizada': [{
            'ocurridoEn': p.ocurrido_en.isoformat(), 'ordenId': str(p.orden_id) if p.orden_id else None,
            'ticker': p.ticker, 'resultado': _dinero(p.resultado)} for p in pyg],
        'totales': {
            'compras': _dinero(compras),
            'ventas': _dinero(ventas),
            'comisiones': _dinero(suma(comisiones, 'total')),
            'pygRealizada': _dinero(suma(pyg, 'resultado')),
            'depositos': _dinero(suma(movimientos, 'monto', lambda m: m.tipo in ('DEPOSITO', 'REVERSO_DEPOSITO'))),
            'retiros': _dinero(-suma(movimientos, 'monto', lambda m: m.tipo in ('RETIRO', 'REVERSO_RETIRO'))),
            'numeroTransacciones': len(ejecuciones),
        },
    }


def _excel(valor):
    """Coma decimal para Excel en español; los textos y fechas quedan igual."""
    if isinstance(valor, str) and valor.replace('-', '', 1).replace('.', '', 1).isdigit():
        return valor.replace('.', ',')
    return '' if valor is None else valor


def a_csv(datos):
    salida = io.StringIO()
    salida.write('﻿')  # BOM: Excel detecta UTF-8 (tildes y ñ).
    w = csv.writer(salida, delimiter=';', lineterminator='\r\n')

    def seccion(titulo, columnas, filas, claves):
        w.writerow([titulo])
        w.writerow(columnas)
        for fila in filas:
            w.writerow([_excel(fila[c]) for c in claves])
        w.writerow([])

    w.writerow(['Reporte de Acciones UD'])
    w.writerow(['Usuario', datos['usuarioId']])
    w.writerow(['Periodo', datos['desde'], datos['hasta']])
    w.writerow(['Datos actualizados hasta', datos['datosHasta'] or 'sin eventos procesados'])
    w.writerow([])
    t = datos['totales']
    seccion('Resumen (USD)', ['Concepto', 'Valor'], [
        {'c': 'Compras', 'v': t['compras']}, {'c': 'Ventas', 'v': t['ventas']},
        {'c': 'Comisiones pagadas', 'v': t['comisiones']},
        {'c': 'Ganancias y pérdidas realizadas', 'v': t['pygRealizada']},
        {'c': 'Depósitos', 'v': t['depositos']}, {'c': 'Retiros', 'v': t['retiros']},
        {'c': 'Número de transacciones', 'v': str(t['numeroTransacciones'])},
    ] + ([] if datos['saldo'] is None else [
        {'c': 'Saldo disponible', 'v': datos['saldo']['disponible']},
        {'c': 'Saldo reservado', 'v': datos['saldo']['reservado']},
    ]), ['c', 'v'])
    seccion('Activos actuales', ['Ticker', 'Mercado', 'Sector', 'Cantidad', 'Costo promedio', 'Costo total'],
            datos['posiciones'], ['ticker', 'mercadoCodigo', 'sector', 'cantidad', 'costoPromedio', 'costoTotal'])
    seccion('Transacciones', ['Fecha', 'Orden', 'Ticker', 'Mercado', 'Lado', 'Cantidad', 'Precio', 'Monto'],
            datos['transacciones'],
            ['ejecutadaEn', 'ordenId', 'ticker', 'mercadoCodigo', 'lado', 'cantidad', 'precio', 'monto'])
    seccion('Comisiones', ['Fecha', 'Orden', 'Ticker', 'Base', 'Porcentaje', 'Total'], datos['comisiones'],
            ['ocurridoEn', 'ordenId', 'ticker', 'base', 'porcentaje', 'total'])
    seccion('Ganancias y pérdidas realizadas', ['Fecha', 'Orden', 'Ticker', 'Resultado'], datos['pygRealizada'],
            ['ocurridoEn', 'ordenId', 'ticker', 'resultado'])
    seccion('Depósitos y retiros', ['Fecha', 'Tipo', 'Monto'], datos['movimientos'], ['ocurridoEn', 'tipo', 'monto'])
    return salida.getvalue()
