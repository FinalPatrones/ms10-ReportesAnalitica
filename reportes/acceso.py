"""Usuario autenticado según inf01: ``X-Usuario-Id`` y ``X-Usuario-Roles``.

inf01 valida el JWT con ms01 (``auth_request``) y descarta las cabeceras ``X-Usuario-*``
que mande el cliente, así que aquí se confía en ellas. Sin ``X-Usuario-Id`` la petición no
pasó por inf01: 401.
"""

import logging
import uuid
from dataclasses import dataclass

from django.http import JsonResponse

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Sesion:
    usuario_id: uuid.UUID
    roles: frozenset


def problema(estado, titulo, detalle):
    """Error RFC 9457."""
    cuerpo = {'type': 'about:blank', 'title': titulo, 'status': estado, 'detail': detalle}
    respuesta = JsonResponse(cuerpo, status=estado, json_dumps_params={'ensure_ascii': False})
    respuesta['Content-Type'] = 'application/problem+json'
    return respuesta


def sesion(request):
    try:
        usuario = uuid.UUID(request.headers.get('X-Usuario-Id', ''))
    except ValueError:
        return None
    roles = frozenset(r.strip() for r in request.headers.get('X-Usuario-Roles', '').split(',') if r.strip())
    return Sesion(usuario, roles)


def sin_sesion():
    return problema(401, 'Sin sesión', 'Inicie sesión para ver sus reportes')


def denegado(request, s, rol):
    # CA2 de HU-55: el intento denegado queda registrado (logs técnicos → ms14).
    log.warning('Acceso denegado a %s: usuario %s sin rol %s', request.path, s.usuario_id, rol)
    return problema(403, 'Acceso denegado', f'Solo el rol {rol} puede ver este reporte')
