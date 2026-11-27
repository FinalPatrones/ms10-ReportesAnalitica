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


def asunto(etiqueta):
    return f'Su reporte mensual de Acciones UD · {etiqueta}'


def mensaje(datos, etiqueta, nombre=''):
    """Texto llano del reporte para la notificación (ms08 lo envía por correo)."""
    t = datos['totales']
    saludo = f'Hola, {nombre}.' if nombre else 'Hola.'
    lineas = [
        saludo,
        f'Este es el resumen de su actividad en Acciones UD durante {etiqueta} '
        f'(del {datos["desde"]} al {datos["hasta"]}).',
        '',
        f'Transacciones: {t["numeroTransacciones"]}',
        f'Compras: USD {t["compras"]}',
        f'Ventas: USD {t["ventas"]}',
        f'Comisiones pagadas: USD {t["comisiones"]}',
        f'Ganancias y pérdidas realizadas: USD {t["pygRealizada"]}',
        f'Depósitos: USD {t["depositos"]}',
        f'Retiros: USD {t["retiros"]}',
    ]
    if datos['saldo']:
        lineas.append(f'Saldo disponible: USD {datos["saldo"]["disponible"]}')
    lineas += [
        '',
        'Puede ver el detalle y descargar el PDF o el CSV en la sección Reportes de la plataforma.',
    ]
    if datos['datosHasta']:
        lineas.append(f'Datos actualizados hasta {datos["datosHasta"]}.')
    return '\n'.join(lineas)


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

    def enviar(self, destino, texto, asunto_correo):
        # El reporte va por correo: es el canal universal del proyecto para reportes y lo
        # tiene cualquier usuario (ms08 con Resend). ms01 entrega el correo en /contacto.
        cuerpo = {'canal': 'correo', 'destino': destino, 'mensaje': texto, 'asunto': asunto_correo}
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
            cliente.enviar(destino, mensaje(datos, etiqueta, contacto.get('nombre', '')), asunto(etiqueta))
        except httpx.HTTPError as exc:
            log.warning('ms08 no aceptó el envío de %s (%s)', sub.usuario_id, type(exc).__name__)
            fallidos += 1
            continue
        SuscripcionReporteMensual.objects.filter(usuario_id=sub.usuario_id).update(ultimo_periodo=etiqueta)
        enviados += 1

    return Resultado(enviados=enviados, sin_actividad=sin_actividad, sin_contacto=sin_contacto, fallidos=fallidos)
