"""Consumidor de eventos de ms10. Corre como contenedor aparte (inf04: ``ms10-consumidor``)
con la misma imagen que el servidor web."""

import logging
import signal
import time

import pika.exceptions
from django.conf import settings
from django.core.management.base import BaseCommand

from ...consumidor import Consumidor, conectar

log = logging.getLogger(__name__)

ESPERA_RECONEXION_SEGUNDOS = 5


def _detener(_signum, _frame):
    raise KeyboardInterrupt


class Command(BaseCommand):
    help = 'Consume ms10.eventos (/soporte) y actualiza los modelos de lectura de bd_reportes.'

    def handle(self, *args, **_opciones):
        signal.signal(signal.SIGTERM, _detener)
        consumidor = Consumidor()
        while True:
            conexion = None
            try:
                conexion = conectar()
                canal = conexion.channel()
                canal.basic_qos(prefetch_count=settings.RABBITMQ_PREFETCH)
                canal.basic_consume(queue=settings.RABBITMQ_COLA, on_message_callback=consumidor.procesar)
                log.info('Escuchando la cola %s', settings.RABBITMQ_COLA)
                canal.start_consuming()
            except KeyboardInterrupt:
                log.info('Deteniendo el consumidor')
                if conexion and conexion.is_open:
                    conexion.close()
                return
            except (pika.exceptions.AMQPError, OSError) as exc:
                log.warning('Conexión con RabbitMQ perdida (%s); reintento en %ss',
                            type(exc).__name__, ESPERA_RECONEXION_SEGUNDOS)
                time.sleep(ESPERA_RECONEXION_SEGUNDOS)
