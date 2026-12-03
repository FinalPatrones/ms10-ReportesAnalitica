"""Reporte mensual automático (HU-57 · RF-30 · CU-18).

El usuario activa el envío mensual en su perfil (``GET/PUT /reportes/usuario/suscripcion-mensual``);
el planificador ``generar_reportes_mensuales`` recorre a quienes lo activaron, arma el reporte
del mes cerrado con los mismos modelos de lectura del reporte bajo demanda (``usuario.reporte``)
y pide a ms08 que lo notifique por el canal preferido del usuario.

ms10 no guarda datos de contacto (es analítica CQRS): el canal y el destino los resuelve ms01
en ``GET /interno/usuarios/{id}/contacto`` (S5-02), el mismo endpoint que usa ms08. El envío lo
hace ms08 en ``POST /interno/envios``. Si falta el contacto o el envío falla, se registra y se
sigue con el resto: un usuario no bloquea a los demás, y el mes no se marca como enviado para
reintentarlo en la próxima corrida.
"""

import logging
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx
from django.conf import settings

from . import usuario
from .models import SuscripcionReporteMensual

log = logging.getLogger(__name__)


def periodo_anterior(hoy=None):
    """``(etiqueta AAAA-MM, primer día, último día)`` del mes calendario ya cerrado."""
    hoy = hoy or datetime.now(UTC).date()
    anio, mes = (hoy.year - 1, 12) if hoy.month == 1 else (hoy.year, hoy.month - 1)
    inicio = date(anio, mes, 1)
    fin = date(anio, mes, monthrange(anio, mes)[1])
    return f'{anio:04d}-{mes:02d}', inicio, fin


MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
         'noviembre', 'diciembre')
# Pantalla del frontend a la que lleva el botón "Ver en Acciones UD" del correo.
ENLACE_REPORTES = '/app/reportes'


def nombre_periodo(etiqueta):
    """``2026-10`` → ``octubre de 2026``."""
    anio, mes = etiqueta.split('-')
    return f'{MESES[int(mes) - 1]} de {anio}'


def dinero(valor, moneda='USD'):
    """Igual que los avisos de ms08 (``dinero`` de formato.ts): ``1520.355`` → ``US$ 1.520,36``."""
    try:
        fijo = Decimal(str(valor)).quantize(Decimal('0.01'), ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return f'{moneda} {valor}'
    entero, fraccion = f'{abs(fijo):.2f}'.split('.')
    simbolo = 'US$' if moneda == 'USD' else moneda
    miles = f'{int(entero):,}'.replace(',', '.')
    return f'{"-" if fijo < 0 else ""}{simbolo} {miles},{fraccion}'


def _fecha(valor):
    """``2026-10-31`` (o ISO con hora) → ``31/10/2026``."""
    try:
        return date.fromisoformat(str(valor)[:10]).strftime('%d/%m/%Y')
    except ValueError:
        return str(valor)


def titulo(etiqueta):
    """Encabezado del correo, como los avisos ("Orden ejecutada: AAPL")."""
    return f'Su reporte mensual de {nombre_periodo(etiqueta)}'


def asunto(etiqueta):
    """Mismo patrón de asunto que los avisos de ms08: ``Acciones UD: <título>``."""
    return f'Acciones UD: {titulo(etiqueta)}'


def mensaje(datos, etiqueta, nombre=''):
    """Texto del reporte. ms08 lo pone en la plantilla de los avisos (la misma del correo de
    una orden ejecutada): cada bloque separado por una línea en blanco es un párrafo."""
    t = datos['totales']
    moneda = (datos.get('saldo') or {}).get('moneda') or 'USD'
    saludo = f'Hola, {nombre}.' if nombre else 'Hola.'
    bloques = [
        f'{saludo} Este es el resumen de su actividad en Acciones UD durante {nombre_periodo(etiqueta)} '
        f'(del {_fecha(datos["desde"])} al {_fecha(datos["hasta"])}).',
        '\n'.join([
            f'Transacciones: {t["numeroTransacciones"]}',
            f'Compras: {dinero(t["compras"])}',
            f'Ventas: {dinero(t["ventas"])}',
            f'Comisiones pagadas: {dinero(t["comisiones"])}',
            f'Ganancias y pérdidas realizadas: {dinero(t["pygRealizada"])}',
            f'Depósitos: {dinero(t["depositos"])}',
            f'Retiros: {dinero(t["retiros"])}',
        ]),
    ]
    if datos['saldo']:
        bloques.append(f'Saldo disponible: {dinero(datos["saldo"]["disponible"], moneda)}')
    cierre = 'Puede ver el detalle y descargar el PDF o el CSV en la sección Reportes de la plataforma.'
    if datos['datosHasta']:
        cierre += f' Datos actualizados hasta el {_fecha(datos["datosHasta"])}.'
    bloques.append(cierre)
    return '\n\n'.join(bloques)


@dataclass(frozen=True)
class Resultado:
    enviados: int = 0
    sin_actividad: int = 0
    sin_contacto: int = 0
    fallidos: int = 0


class _Cliente:
    """Llamadas HTTP a ms01 (contacto) y ms08 (envío), por la red backend."""

    def __init__(self, http=None):
        self.http = http or httpx
        self.timeout = settings.MENSUAL_TIMEOUT_SEGUNDOS

    def contacto(self, usuario_id):
        r = self.http.get(f'{settings.MS01_URL.rstrip("/")}/interno/usuarios/{usuario_id}/contacto',
                          timeout=self.timeout)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def enviar(self, destino, texto, asunto_correo, titulo_correo=None):
        # El reporte va por correo: es el canal universal del proyecto para reportes y lo
        # tiene cualquier usuario (ms08 con Resend). ms01 entrega el correo en /contacto.
        # ms08 lo arma con la plantilla de los avisos (título, párrafos y botón).
        cuerpo = {'canal': 'correo', 'destino': destino, 'mensaje': texto, 'asunto': asunto_correo,
                  'enlace': ENLACE_REPORTES}
        if titulo_correo:
            cuerpo['titulo'] = titulo_correo
        r = self.http.post(f'{settings.MS08_URL.rstrip("/")}/interno/envios', json=cuerpo, timeout=self.timeout)
        r.raise_for_status()


def _hubo_actividad(datos):
    """Hubo algo que reportar en el mes: ejecuciones o movimientos de dinero."""
    return bool(datos['transacciones'] or datos['movimientos'] or datos['comisiones'] or datos['pygRealizada'])


def generar(hoy=None, http=None):
    """Genera y notifica el reporte del mes cerrado a cada suscriptor activo.

    Idempotente por mes: a quien ya se le envió este periodo se le salta. Devuelve el conteo.
    """
    etiqueta, desde, hasta = periodo_anterior(hoy)
    cliente = _Cliente(http)
    enviados = sin_actividad = sin_contacto = fallidos = 0

    for sub in SuscripcionReporteMensual.objects.filter(activo=True).exclude(ultimo_periodo=etiqueta):
        datos = usuario.reporte(sub.usuario_id, desde, hasta)
        if not _hubo_actividad(datos):
            # Sin operaciones ni movimientos de dinero en el mes: no se envía (como el resumen
            # diario de CU-33). El saldo acumulado por sí solo no justifica un correo mensual.
            sin_actividad += 1
            continue
        try:
            contacto = cliente.contacto(sub.usuario_id)
        except httpx.HTTPError as exc:
            log.warning('No se pudo pedir el contacto de %s a ms01 (%s)', sub.usuario_id, type(exc).__name__)
            fallidos += 1
            continue
        destino = (contacto or {}).get('correo')
        if not destino:
            log.info('Usuario %s sin correo en ms01: se omite', sub.usuario_id)
            sin_contacto += 1
            continue
        try:
            cliente.enviar(destino, mensaje(datos, etiqueta, contacto.get('nombre', '')), asunto(etiqueta),
                           titulo(etiqueta))
        except httpx.HTTPError as exc:
            log.warning('ms08 no aceptó el envío de %s (%s)', sub.usuario_id, type(exc).__name__)
            fallidos += 1
            continue
        SuscripcionReporteMensual.objects.filter(usuario_id=sub.usuario_id).update(ultimo_periodo=etiqueta)
        enviados += 1

    return Resultado(enviados=enviados, sin_actividad=sin_actividad, sin_contacto=sin_contacto, fallidos=fallidos)
