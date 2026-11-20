"""Datos de demostración de tres trimestres para el dashboard de la junta (AUD-175, apoyo AUD-220).

Todo queda con ``sembrado=True`` y con IDs derivados de una semilla fija, así que:

- nunca aparece en el reporte de un usuario real;
- volver a correrlo no duplica (``--rehacer`` borra y vuelve a sembrar; ``--borrar`` solo borra);
- con la misma fecha produce siempre las mismas cifras.

    python manage.py sembrar_junta              # siembra si no hay datos sembrados
    python manage.py sembrar_junta --rehacer
    python manage.py sembrar_junta --borrar
"""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from ...junta import trimestres
from ...models import Accion, Comision, Ejecucion, EventoSuscripcion, InteresUsuario, Usuario, UsuarioRol

ESPACIO = uuid.UUID('5e3d0a10-0000-4000-8000-000000000a1d')
ACCIONES = [
    ('AAPL', 'NASDAQ', 'TECNOLOGIA', 'Apple Inc.', 230), ('MSFT', 'NASDAQ', 'TECNOLOGIA', 'Microsoft', 420),
    ('NVDA', 'NASDAQ', 'TECNOLOGIA', 'NVIDIA', 135), ('AMZN', 'NASDAQ', 'CONSUMO', 'Amazon', 190),
    ('JPM', 'NYSE', 'FINANZAS', 'JPMorgan Chase', 240), ('KO', 'NYSE', 'CONSUMO', 'Coca-Cola', 70),
    ('XOM', 'NYSE', 'ENERGIA', 'Exxon Mobil', 115), ('PFE', 'NYSE', 'SALUD', 'Pfizer', 27),
    ('ABBV', 'NYSE', 'SALUD', 'AbbVie', 190),
]
SECTORES = ['TECNOLOGIA', 'FINANZAS', 'CONSUMO', 'ENERGIA', 'SALUD']
COMISION = Decimal('0.02')
# Usuarios nuevos y operaciones por trimestre: crecen para que se vea una tendencia.
NUEVOS = (28, 41, 57)
OPERACIONES_POR_ACTIVO = (3, 4, 5)


def _id(*partes):
    return uuid.uuid5(ESPACIO, '/'.join(str(p) for p in partes))


COMISIONISTA = _id('comisionista', 'carlos')


def borrar():
    ids = list(Usuario.objects.filter(sembrado=True).values_list('usuario_id', flat=True))
    InteresUsuario.objects.filter(usuario_id__in=ids).delete()
    for modelo in (Ejecucion, Comision, EventoSuscripcion, Usuario):
        modelo.objects.filter(sembrado=True).delete()
    return len(ids)


def sembrar(ahora=None, semilla=42):
    ahora = ahora or datetime.now(UTC)
    azar = random.Random(semilla)
    for ticker, mercado, sector, empresa, _precio in ACCIONES:
        Accion.objects.get_or_create(ticker=ticker, defaults={'mercado': mercado, 'sector': sector, 'empresa': empresa})
    usuarios = []
    cifras = {'usuarios': 0, 'ejecuciones': 0, 'suscripciones': 0}
    for indice, (_etiqueta, inicio, fin) in enumerate(trimestres(3, ahora)):
        fin = min(fin, ahora)
        dias = max((fin - inicio).days, 1)
        for n in range(NUEVOS[indice]):
            uid = _id('usuario', indice, n)
            registrado = inicio + timedelta(days=azar.randrange(dias), hours=azar.randrange(24))
            nivel = azar.choices(('PRINCIPIANTE', 'INTERMEDIO', 'AVANZADO'), weights=(5, 3, 2))[0]
            usuario = Usuario.objects.create(usuario_id=uid, registrado_en=registrado, nivel_experiencia=nivel,
                                             sembrado=True)
            UsuarioRol.objects.create(usuario=usuario, rol='INVERSIONISTA')
            if azar.random() < 0.08:
                UsuarioRol.objects.create(usuario=usuario, rol='COMISIONISTA')
            for sector in azar.sample(SECTORES, azar.randint(1, 3)):
                InteresUsuario.objects.create(usuario_id=uid, tipo='SECTOR', codigo=sector, desde=registrado)
            for mercado in azar.sample(['NYSE', 'NASDAQ'], azar.randint(1, 2)):
                InteresUsuario.objects.create(usuario_id=uid, tipo='MERCADO', codigo=mercado, desde=registrado)
            if azar.random() < 0.3:
                plan = 'ANUAL' if azar.random() < 0.4 else 'MENSUAL'
                usuario.premium_hasta = registrado + timedelta(days=365 if plan == 'ANUAL' else 30 * 8)
                usuario.save(update_fields=['premium_hasta'])
                EventoSuscripcion.objects.create(
                    event_id=_id('suscripcion', uid), usuario_id=uid, suscripcion_id=_id('sus', uid),
                    tipo=EventoSuscripcion.Tipo.ACTIVADA, plan=plan, monto=Decimal(settings.PRECIO_PLAN[plan]),
                    ocurrido_en=registrado, sembrado=True)
                cifras['suscripciones'] += 1
            usuarios.append(usuario)
            cifras['usuarios'] += 1
        # Activos del trimestre: alrededor del 60 % de los registrados hasta ahora.
        activos = [u for u in usuarios if azar.random() < 0.6]
        for usuario in activos:
            # Uno de cada cinco opera con comisionista (escenario 6): la comisión se reparte 60/40.
            comisionista = COMISIONISTA if int(usuario.usuario_id) % 5 == 0 else None
            for k in range(azar.randint(1, OPERACIONES_POR_ACTIVO[indice])):
                ticker, mercado, _sector, _empresa, base = azar.choice(ACCIONES)
                cantidad = Decimal(azar.randint(1, 25))
                precio = (Decimal(base) * Decimal(str(1 + azar.uniform(-0.08, 0.08)))).quantize(Decimal('0.01'))
                momento = max(inicio, usuario.registrado_en) + timedelta(hours=azar.randrange(24 * dias))
                momento = min(momento, fin - timedelta(minutes=1))
                orden = _id('orden', usuario.usuario_id, indice, k)
                Ejecucion.objects.create(
                    ejecucion_id=f'sembrado-{orden}', orden_id=orden, usuario_id=usuario.usuario_id,
                    comisionista_id=comisionista, mercado=mercado,
                    ticker=ticker, lado='COMPRA' if azar.random() < 0.65 else 'VENTA', cantidad=cantidad,
                    precio=precio, ejecutada_en=momento, sembrado=True)
                base_comision = cantidad * precio
                total = (base_comision * COMISION).quantize(Decimal('0.01'))
                parte = (total * Decimal('0.4')).quantize(Decimal('0.01')) if comisionista else Decimal('0')
                Comision.objects.create(
                    event_id=_id('comision', orden), orden_id=orden, usuario_id=usuario.usuario_id,
                    comisionista_id=comisionista, base=base_comision, porcentaje=Decimal('2.00'), total=total,
                    parte_plataforma=total - parte, parte_comisionista=parte, ocurrido_en=momento, sembrado=True)
                cifras['ejecuciones'] += 1
    return cifras


class Command(BaseCommand):
    help = 'Siembra datos de demostración de tres trimestres para el dashboard de la junta.'

    def add_arguments(self, parser):
        parser.add_argument('--rehacer', action='store_true', help='Borra los sembrados y vuelve a sembrar.')
        parser.add_argument('--borrar', action='store_true', help='Solo borra los datos sembrados.')

    @transaction.atomic
    def handle(self, *args, **op):
        if op['borrar'] or op['rehacer']:
            self.stdout.write(f'Usuarios sembrados borrados: {borrar()}')
            if op['borrar']:
                return
        elif Usuario.objects.filter(sembrado=True).exists():
            self.stdout.write('Ya hay datos sembrados; use --rehacer para regenerarlos.')
            return
        cifras = sembrar()
        self.stdout.write(self.style.SUCCESS(
            f"Sembrados {cifras['usuarios']} usuarios, {cifras['ejecuciones']} ejecuciones y "
            f"{cifras['suscripciones']} suscripciones en tres trimestres."))
