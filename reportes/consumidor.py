"""Consumo de ``ms10.eventos`` (inf02, vhost /soporte).

La cola y sus bindings los crea inf05 (rol bases_datos); aquí se usan en modo pasivo.
Por cada mensaje: se valida el sobre (si no cumple, ``nack`` sin reencolar → DLQ), se
proyecta en bd_reportes con su inbox y se hace ``ack`` después del commit. Un error de
la base u otro temporal reencola el mensaje tras una espera: los reportes pueden ir
atrasados, pero nunca pierden eventos.
"""

import logging
import time

import pika
from django.conf import settings
from django.db import close_old_connections

from .evento import EventoInvalido, leer_evento
from .proyecciones import proyectar

log = logging.getLogger(__name__)

ESPERA_ERROR_SEGUNDOS = 5


def conectar() -> pika.BlockingConnection:
    parametros = pika.URLParameters(settings.RABBITMQ_URL)
    parametros.heartbeat = 60
    parametros.blocked_connection_timeout = 30
    return pika.BlockingConnection(parametros)


class Consumidor:
    def __init__(self, espera_error: float = ESPERA_ERROR_SEGUNDOS):
        self.espera_error = espera_error

    def procesar(self, canal, metodo, _propiedades, cuerpo) -> None:
        """Callback de pika."""
        close_old_connections()
        try:
            evento = leer_evento(cuerpo)
        except EventoInvalido as exc:
            log.error('Mensaje descartado, sobre inválido (va a la DLQ): %s', exc)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=False)
            return
        try:
            nuevo = proyectar(evento)
        except EventoInvalido as exc:
            log.error('Evento %s (%s) fuera del contrato (va a la DLQ): %s', evento.event_id, evento.tipo, exc)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=False)
            return
        except Exception:
            log.exception('No se pudo proyectar el evento %s (%s); se reencola', evento.event_id, evento.tipo)
            time.sleep(self.espera_error)
            canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
            return
        if nuevo:
            log.info('Proyectado %s %s', evento.tipo, evento.event_id)
        canal.basic_ack(delivery_tag=metodo.delivery_tag)
