# Reporte del usuario en CSV (AUD-174) — 12 nov 2026

## Decisiones

- **CQRS de verdad:** ms10 nunca consulta las bases de otros servicios. Proyecta los eventos de `ms10.eventos` (`/soporte`) en `bd_reportes`, con inbox por `eventId`.
  - La cola ya existía (inf05) y tenía **105 eventos acumulados** sin límite de tamaño: al desplegar el consumidor, el reporte arranca con la historia real.
- **Sector de cada acción:** ms02 (`GET /acciones/{ticker}`, red backend) lo da una vez y se guarda en `accion`. Si ms02 no responde queda `SIN_SECTOR` y se resuelve en la siguiente ejecución: el reporte nunca se bloquea.
- **Orden de llegada:** no está garantizado. `saldo` y `posicion` se actualizan solo si el evento es más nuevo que lo guardado.
- **Dinero del reporte:** `SaldoActualizado` también sale por reservas y liberaciones (`RESERVA`, `LIBERACION`). El reporte solo cuenta como depósitos y retiros `DEPOSITO`, `RETIRO` y sus reversos. Compras y ventas salen de las ejecuciones.
- **"Hasta qué momento":** `datosHasta` es el `ocurridoEn` más reciente proyectado. Va en el JSON y en la cuarta fila del CSV.
- **Excel en español:** UTF-8 con BOM (tildes), separador `;` y coma decimal.
- **Formato del endpoint:** el CSV sale del mismo endpoint con `formato=csv`, en vez de `POST /reportes/exportaciones`. Es síncrono porque el volumen de un usuario es pequeño. La exportación en segundo plano y el PDF quedan pendientes (HU-54 CA2).
- **Autenticación:** con las cabeceras de inf01 (`X-Usuario-Id`, `X-Usuario-Roles`), igual que ms09.
- **OpenAPI:** con drf-spectacular en `/docs/openapi.json` y `/docs/`. Un middleware respeta `X-Forwarded-Prefix` para `/ms10/docs/`.
- **Base de datos:** `DATABASE_URL` (db01). El servidor web migra al arrancar (`MS10_MIGRAR=1`, el valor por defecto) y el consumidor no.

## Verificación

- `make calidad`: compileall, Ruff, Pylint 10/10, **22 pruebas** y cobertura del **92 %**.
- La prueba `test_cuadra_con_el_portafolio_de_ms06` reproduce el caso real del 9-nov (depósito, compra de 10 AAPL, comisión del 2 % y reverso). Su saldo es 6.565,80, el mismo que muestra ms06.
- Postman (`make integracion` contra ms10 local): 6/6.
