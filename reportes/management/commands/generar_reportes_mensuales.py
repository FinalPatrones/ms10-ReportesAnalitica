"""Planificador del reporte mensual automático (HU-57 · RF-30 · CU-18).

Lo dispara el scheduler el primer día de cada mes (inf04: un contenedor one-shot o un cron del
host que corre ``python manage.py generar_reportes_mensuales``). Recorre a quienes activaron el
envío mensual, arma el reporte del mes ya cerrado y pide a ms08 que lo notifique por correo.

Es idempotente por mes: a quien ya recibió el periodo no se le reenvía, así que volver a correrlo
el mismo día no duplica avisos.

    python manage.py generar_reportes_mensuales            # mes anterior al de hoy
    python manage.py generar_reportes_mensuales --fecha 2026-12-01
"""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from ...mensual import generar


class Command(BaseCommand):
    help = 'Genera y notifica el reporte mensual del mes cerrado a quienes lo activaron (HU-57).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fecha', help='Día de referencia AAAA-MM-DD; se reporta el mes anterior. Por defecto, hoy.')

    def handle(self, *args, **op):
        hoy = None
        if op.get('fecha'):
            try:
                hoy = date.fromisoformat(op['fecha'])
            except ValueError as exc:
                raise CommandError('--fecha debe tener el formato AAAA-MM-DD') from exc
        r = generar(hoy=hoy)
        self.stdout.write(self.style.SUCCESS(
            f'Reporte mensual: {r.enviados} enviados, {r.sin_actividad} sin actividad, '
            f'{r.sin_contacto} sin contacto, {r.fallidos} fallidos.'))
