"""``X-Forwarded-Prefix`` de inf01 → ``SCRIPT_NAME``, para que Swagger UI arme bien sus enlaces.

inf01 publica la documentación como ``/ms10/docs/`` (repositorios/CLAUDE.md §10). Solo se
aceptan prefijos simples (``/ms10``) para no dejar que un cliente altere las rutas.
"""

import re

from django.urls import get_script_prefix, set_script_prefix

_PREFIJO = re.compile(r'^/[a-z0-9-]{1,20}$')


class PrefijoReenviado:
    def __init__(self, siguiente):
        self.siguiente = siguiente

    def __call__(self, request):
        prefijo = request.headers.get('X-Forwarded-Prefix', '')
        if not _PREFIJO.match(prefijo):
            return self.siguiente(request)
        # Django fija el prefijo antes del middleware: reverse() lo usa para armar las URL.
        anterior = get_script_prefix()
        request.META['SCRIPT_NAME'] = prefijo
        set_script_prefix(prefijo + '/')
        try:
            return self.siguiente(request)
        finally:
            set_script_prefix(anterior)
