# Reporte mensual automático (HU-57)

27-nov-2026 · rama `feat/ms10/reportes/reporte-mensual-automatico`

## Qué pide la historia

HU-57 (`RF-30` · CU-18 · Could): *como inversionista, quiero recibir mi reporte cada mes si lo pedí, para no tener que generarlo.* CA1: el planificador genera el reporte mensual para quien lo activó y lo notifica. El catálogo (5.3) lo lista como función de ms10: "reporte mensual automático para quien lo pidió".

## Diseño

ms10 es analítica CQRS y **no guarda datos de contacto**. El patrón del proyecto (S5-02) es que el envío lo hace ms08 y el contacto lo resuelve ms01; por eso:

- **Suscripción.** Modelo `suscripcion_reporte_mensual` (`usuario_id`, `activo`, `ultimo_periodo`, migración `0003`) y `GET/PUT /reportes/usuario/suscripcion-mensual` (JWT). El usuario activa o desactiva el envío desde su perfil (UI-INV-21). Se gestiona en ms10 porque el catálogo fijo de `PreferenciasActualizadas` (E02) no incluye un evento de reporte mensual y no hace falta tocar ms01 ni los enlaces de inf02.
- **Planificador.** El comando `generar_reportes_mensuales` lo corre el scheduler al cerrar el mes (contenedor one-shot o cron del host). Recorre a los activos, arma el reporte del **mes calendario cerrado** con `usuario.reporte` (el mismo del reporte bajo demanda), pide el contacto a ms01 (`GET /interno/usuarios/{id}/contacto`) y el envío a ms08 (`POST /interno/envios`, canal `correo`).
- **Idempotencia.** `ultimo_periodo` (`AAAA-MM`) guarda el último mes enviado: volver a correr el comando el mismo mes no reenvía. Solo se marca el mes cuando ms08 aceptó el envío; si ms08 o ms01 fallan, no se marca y la próxima corrida reintenta.
- **Sin ruido.** No se envía a quien no tuvo actividad en el mes (ejecuciones, comisiones, P&G o movimientos de dinero), igual que el resumen diario de CU-33. El saldo acumulado por sí solo no dispara el correo.
- ms10 **sigue sin publicar eventos**: las dos integraciones nuevas son llamadas HTTP por la red backend (como la que ya hacía a ms02).

## Por qué correo

El reporte va por correo: es el canal universal del proyecto para reportes (ms08 con Resend) y el que tiene cualquier usuario. ms01 entrega el correo en `/contacto`. El canal preferido por evento lo gestiona ms08 con su réplica de E02; ms10 no la tiene y no la necesita para esto.

## Verificación

`make calidad`: compileall, Ruff, Pylint 10/10, **41 pruebas** (11 nuevas en `test_mensual.py`), cobertura **95 %** (`mensual.py` 95 %, comando 100 %). Las pruebas cubren el mes anterior cerrado (incluido el salto de enero a diciembre), el endpoint GET/PUT con validación, y el planificador con ms01 y ms08 simulados (respx): envío correcto, idempotencia por mes, sin actividad, sin contacto (404 de ms01), fallo de ms08 (no marca el mes) y suscripción inactiva.

## Pendiente

- Programar el disparo mensual en inf04 (contenedor one-shot el día 1, o cron del host), con `MS01_URL` y `MS08_URL` del entorno.
- Frontend: interruptor de "reporte mensual" en UI-INV-21 contra `PUT /reportes/usuario/suscripcion-mensual`.
- Si más adelante se quiere adjuntar el PDF/CSV, ms08 tendría que aceptar adjuntos; hoy el aviso es el resumen en texto con enlace a la plataforma.
