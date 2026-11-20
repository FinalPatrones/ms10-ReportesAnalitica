"""Proyección de cada evento de ``ms10.eventos`` en los modelos de lectura.

Cada evento se aplica en una transacción junto con su fila de inbox (``EventoProcesado``):
una entrega repetida no hace nada. Los eventos que no alimentan ningún modelo
(``OrdenEstadoCambiado``, ``PagoFallido`` sin monto…) igual se anotan, para que
``datos_hasta`` refleje hasta dónde se leyó la cola.
"""

import logging
from decimal import Decimal

from django.conf import settings
from django.db import transaction

from . import catalogo
from .evento import Evento
from .models import (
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
    UsuarioRol,
)

log = logging.getLogger(__name__)

CERO = Decimal('0')


def proyectar(evento: Evento) -> bool:
    """Aplica el evento. Devuelve False si ya se había procesado."""
    manejador = MANEJADORES.get(evento.tipo)
    # El catálogo (ms02) se consulta fuera de la transacción: es una llamada de red.
    if evento.tipo in ('OrdenEjecutada', 'OrdenEjecucionParcial'):
        catalogo.accion(evento.texto('ticker', ''), evento.texto('mercadoCodigo', ''))
    with transaction.atomic():
        _, nuevo = EventoProcesado.objects.get_or_create(
            event_id=evento.event_id, defaults={'tipo': evento.tipo, 'ocurrido_en': evento.ocurrido_en})
        if not nuevo:
            return False
        if manejador:
            manejador(evento)
    return True


def _usuario_registrado(e: Evento):
    usuario, _ = Usuario.objects.update_or_create(
        usuario_id=e.uuid('usuarioId'), defaults={'registrado_en': e.ocurrido_en})
    roles = sorted(set(e.lista('roles'))) or ['INVERSIONISTA']
    UsuarioRol.objects.filter(usuario=usuario).exclude(rol__in=roles).delete()
    for rol in roles:
        UsuarioRol.objects.get_or_create(usuario=usuario, rol=rol)


NIVELES = ('PRINCIPIANTE', 'INTERMEDIO', 'AVANZADO')


def _preferencias(e: Evento):
    usuario_id = e.uuid('usuarioId')
    nivel = e.datos.get('nivelExperiencia')
    if nivel in NIVELES:
        # E01 y E02 llegan sin orden garantizado: si el usuario aún no existe se crea con la fecha
        # de E02 y E01 la corrige al llegar (update_or_create de _usuario_registrado).
        Usuario.objects.update_or_create(
            usuario_id=usuario_id, defaults={'nivel_experiencia': nivel},
            create_defaults={'nivel_experiencia': nivel, 'registrado_en': e.ocurrido_en})
    nuevos = {(InteresUsuario.Tipo.MERCADO, c) for c in e.lista('interesesMercado')}
    nuevos |= {(InteresUsuario.Tipo.SECTOR, c) for c in e.lista('interesesSector')}
    actuales = {(i.tipo, i.codigo): i for i in InteresUsuario.objects.filter(usuario_id=usuario_id)}
    for clave, interes in actuales.items():
        if clave not in nuevos:
            interes.delete()
    for tipo, codigo in nuevos - set(actuales):
        InteresUsuario.objects.create(usuario_id=usuario_id, tipo=tipo, codigo=codigo, desde=e.ocurrido_en)


def _ejecucion(e: Evento):
    ticker = e.texto('ticker', '')
    Ejecucion.objects.get_or_create(
        ejecucion_id=e.texto('ejecucionId') or str(e.event_id),
        defaults={
            'orden_id': e.uuid('ordenId'),
            'usuario_id': e.uuid('usuarioId'),
            'comisionista_id': e.uuid('comisionistaId', obligatorio=False),
            'mercado': e.texto('mercadoCodigo') or catalogo.accion(ticker).mercado,
            'ticker': ticker,
            'lado': e.texto('lado', ''),
            'cantidad': e.decimal('cantidadEjecutada'),
            'precio': e.decimal('precioEjecucion'),
            'ejecutada_en': e.fecha('ejecutadaEn'),
        })


def _comision(e: Evento):
    Comision.objects.create(
        event_id=e.event_id,
        orden_id=e.uuid('ordenId'),
        usuario_id=e.uuid('usuarioId'),
        comisionista_id=e.uuid('comisionistaId', obligatorio=False),
        base=e.decimal('base'),
        porcentaje=e.decimal('porcentaje', '0'),
        total=e.decimal('total'),
        parte_plataforma=e.decimal('partePlataforma', str(e.decimal('total'))),
        parte_comisionista=e.decimal('parteComisionista', '0'),
        ocurrido_en=e.ocurrido_en,
    )


def _saldo(e: Evento):
    usuario_id = e.uuid('usuarioId')
    movimiento = e.uuid('movimientoId', obligatorio=False) or e.event_id
    MovimientoSaldo.objects.get_or_create(movimiento_id=movimiento, defaults={
        'usuario_id': usuario_id, 'tipo': e.texto('tipoMovimiento', 'DESCONOCIDO'),
        'monto': e.decimal('monto', '0'), 'orden_id': e.uuid('ordenId', obligatorio=False),
        'ocurrido_en': e.ocurrido_en})
    saldo = Saldo.objects.select_for_update().filter(usuario_id=usuario_id).first()
    if saldo and saldo.actualizado_en > e.ocurrido_en:
        return  # Llegó tarde un saldo más viejo.
    Saldo.objects.update_or_create(usuario_id=usuario_id, defaults={
        'disponible': e.decimal('disponible'), 'reservado': e.decimal('reservado', '0'),
        'moneda': e.texto('moneda', 'USD'), 'actualizado_en': e.ocurrido_en})


def _portafolio(e: Evento):
    usuario_id = e.uuid('usuarioId')
    ticker = e.texto('ticker', '')
    pyg = e.datos.get('pygRealizada')
    if pyg not in (None, ''):
        PygRealizada.objects.get_or_create(event_id=e.event_id, defaults={
            'usuario_id': usuario_id, 'orden_id': e.uuid('ordenId', obligatorio=False), 'ticker': ticker,
            'resultado': e.decimal('pygRealizada'), 'ocurrido_en': e.ocurrido_en})
    actual = Posicion.objects.select_for_update().filter(usuario_id=usuario_id, ticker=ticker).first()
    if actual and actual.actualizado_en > e.ocurrido_en:
        return
    Posicion.objects.update_or_create(usuario_id=usuario_id, ticker=ticker, defaults={
        'mercado': e.texto('mercadoCodigo', ''), 'cantidad': e.decimal('cantidad'),
        'costo_promedio': e.decimal('costoPromedio', '0'), 'actualizado_en': e.ocurrido_en})


def _suscripcion(e: Evento):
    tipo = {'SuscripcionActivada': EventoSuscripcion.Tipo.ACTIVADA,
            'SuscripcionCancelada': EventoSuscripcion.Tipo.CANCELADA,
            'PagoFallido': EventoSuscripcion.Tipo.PAGO_FALLIDO}[e.tipo]
    plan = e.texto('plan', '')
    monto = Decimal(settings.PRECIO_PLAN.get(plan, '0')) if tipo == EventoSuscripcion.Tipo.ACTIVADA else CERO
    usuario_id = e.uuid('usuarioId')
    EventoSuscripcion.objects.create(
        event_id=e.event_id, usuario_id=usuario_id, suscripcion_id=e.uuid('suscripcionId', obligatorio=False),
        tipo=tipo, plan=plan, monto=monto, ocurrido_en=e.ocurrido_en)
    if tipo != EventoSuscripcion.Tipo.PAGO_FALLIDO:
        fin = e.fecha('periodoFin') if (tipo == EventoSuscripcion.Tipo.ACTIVADA
                                         or e.datos.get('cancelarAlFinal')) else e.ocurrido_en
        Usuario.objects.filter(usuario_id=usuario_id).update(premium_hasta=fin)


MANEJADORES = {
    'UsuarioRegistrado': _usuario_registrado,
    'PreferenciasActualizadas': _preferencias,
    'OrdenEjecutada': _ejecucion,
    'OrdenEjecucionParcial': _ejecucion,
    'ComisionLiquidada': _comision,
    'SaldoActualizado': _saldo,
    'PortafolioActualizado': _portafolio,
    'SuscripcionActivada': _suscripcion,
    'SuscripcionCancelada': _suscripcion,
    'PagoFallido': _suscripcion,
}
