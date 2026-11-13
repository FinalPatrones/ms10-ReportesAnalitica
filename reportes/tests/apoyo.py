"""Eventos de prueba con el sobre v1 (contratos-eventos §1.2)."""

import json
import uuid

USUARIO = uuid.UUID('0b6e2f7c-5a1d-4c3e-8f90-2d7a6b1c9e34')
OTRO = uuid.UUID('11111111-2222-3333-4444-555555555555')


def evento(tipo, ocurrido='2026-11-09T14:31:02Z', **datos):
    return {'eventId': str(uuid.uuid4()), 'tipo': tipo, 'version': 1, 'productor': 'ms00',
            'ocurridoEn': ocurrido, **datos}


def cuerpo(tipo, **kwargs):
    return json.dumps(evento(tipo, **kwargs)).encode()


def ejecutada(orden=None, lado='COMPRA', cantidad='10', precio='346.49', ticker='AAPL', usuario=USUARIO,
              ocurrido='2026-11-09T14:31:02Z'):
    return evento('OrdenEjecutada', ocurrido=ocurrido, ordenId=str(orden or uuid.uuid4()), usuarioId=str(usuario),
                  comisionistaId=None, mercadoCodigo='NASDAQ', ticker=ticker, lado=lado, tipoOrden='LIMIT',
                  cantidad=cantidad, moneda='USD', reservaId=str(uuid.uuid4()), ejecucionId=str(uuid.uuid4()),
                  cantidadEjecutada=cantidad, precioEjecucion=precio, cantidadAcumulada=cantidad,
                  cantidadPendiente='0', ejecutadaEn=ocurrido, ordenExternaId='x')


class Canal:
    """Canal de pika simulado: anota ack y nack."""

    def __init__(self):
        self.acks = []
        self.nacks = []

    def basic_ack(self, delivery_tag):
        self.acks.append(delivery_tag)

    def basic_nack(self, delivery_tag, requeue):
        self.nacks.append((delivery_tag, requeue))


class Metodo:
    delivery_tag = 7
