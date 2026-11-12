#!/bin/sh
# Entrypoint de ms10: aplica las migraciones de bd_reportes y ejecuta el comando recibido
# (gunicorn o el consumidor). Solo el servidor web migra (MS10_MIGRAR=1, el valor por
# defecto); el consumidor de inf04 arranca con MS10_MIGRAR=0 para no migrar en paralelo.
set -e
if [ "${MS10_MIGRAR:-1}" = "1" ]; then
  echo "ms10: aplicando migraciones…"
  python manage.py migrate --noinput
fi
exec "$@"
