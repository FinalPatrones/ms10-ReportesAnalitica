"""Mercado y sector de cada acción, pedidos a ms02 (``GET /acciones/{ticker}``) una sola vez.

Si ms02 no responde, la ejecución se guarda igual y el sector queda ``SIN_SECTOR`` hasta
que una consulta posterior lo resuelva: el reporte nunca se bloquea por el catálogo.
"""

import logging

import httpx
from django.conf import settings

from .models import Accion

log = logging.getLogger(__name__)

SIN_SECTOR = 'SIN_SECTOR'


def accion(ticker, mercado='', http=None):
    """La acción guardada o recién consultada; ``None`` si ms02 no respondió."""
    guardada = Accion.objects.filter(ticker=ticker).first()
    if guardada and guardada.sector != SIN_SECTOR:
        return guardada
    try:
        r = (http or httpx).get(f'{settings.MS02_URL.rstrip("/")}/acciones/{ticker}',
                                timeout=settings.MS02_TIMEOUT_SEGUNDOS)
    except httpx.HTTPError as exc:
        log.warning('ms02 no respondió por %s (%s)', ticker, type(exc).__name__)
        r = None
    if r is not None and r.is_success:
        cuerpo = r.json()
        datos = {'mercado': cuerpo.get('codigoMercado') or mercado, 'sector': cuerpo.get('sector') or SIN_SECTOR,
                 'empresa': (cuerpo.get('empresa') or '')[:120]}
    elif guardada:
        return guardada
    else:
        datos = {'mercado': mercado, 'sector': SIN_SECTOR, 'empresa': ''}
    nueva, _ = Accion.objects.update_or_create(ticker=ticker, defaults=datos)
    return nueva


def sector_de(ticker):
    a = Accion.objects.filter(ticker=ticker).first()
    return a.sector if a else SIN_SECTOR
