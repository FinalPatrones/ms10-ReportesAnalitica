# Contratos — ms10 Reportes y Analítica

> **Estado (12-nov):** implementados el consumo de eventos con inbox, los modelos de lectura `GET /reportes/usuario/resumen` (JSON y CSV, AUD-174) y `GET /reportes/junta/dashboard` (AUD-175). La especificación OpenAPI se genera desde el código en `/docs/openapi.json`. Los demás endpoints siguen pendientes.

**Convenciones de rutas**

- Las rutas públicas se exponen como `/api/<ruta>` a través de inf01 (Nginx) y requieren el JWT emitido por ms01.

## Endpoints REST

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/reportes/usuario/resumen?desde=&hasta=&formato=` | JWT | **Implementado.** P&G realizada, activos actuales, transacciones, comisiones y depósitos/retiros del periodo (por defecto, 90 días; máximo, 2 años). `datosHasta` = `ocurridoEn` del último evento proyectado. `formato=csv`: CSV para Excel (UTF-8 con BOM, `;`, coma decimal) con `Content-Disposition`. 400/401 en RFC 9457. |
| GET · PUT | `/reportes/usuario/suscripcion-mensual` | JWT | **Implementado (HU-57).** Estado del reporte mensual automático (`{ activo, ultimoPeriodo }`) y su activación con `{ "activo": true\|false }`. El planificador `generar_reportes_mensuales` genera el reporte del mes cerrado para los activos y pide a ms08 que lo notifique por correo; el contacto lo da ms01 (`GET /interno/usuarios/{id}/contacto`). Idempotente por mes. |
| GET | `/reportes/usuario/comisiones` | JWT | Comisiones pagadas con desglose. |
| GET | `/reportes/comisionista/clientes` | JWT · comisionista | Portafolio por cliente. |
| GET | `/reportes/comisionista/comisiones` | JWT · comisionista | Comisiones del comisionista. |
| GET | `/reportes/junta/dashboard?trimestres=3&sembrados=true&formato=json` | JWT · `JUNTA_DIRECTIVA` | **Implementado (AUD-175; completado el 18-nov).** Por trimestre (del más viejo al actual): `usuariosRegistrados` (acumulado), `usuariosNuevos`, `usuariosActivos` (con una ejecución o un depósito/retiro), `transacciones`, `volumen`, `ingresos {comisiones, suscripciones, total, porFuente {usuarios, conComisionista, suscripciones, pagadoComisionistas}}`, `porMercado [{mercado, usuarios, transacciones, volumen, comisiones}]`, `porSector [{sector, usuarios, transacciones, volumen}]`, `tiposUsuario {premium, basico, porRol, porNivel {PRINCIPIANTE, INTERMEDIO, AVANZADO, SIN_DATO}, conComisionista, transaccionesPorGrupo [{grupo, mercado, transacciones}]}`, `intereses {mercados, sectores}`, `nuevosPorInteres {mercados, sectores}` (intereses de los registrados en el trimestre), `variacionVolumenPct` y `variacionActivosPct`. Más `datosHasta` e `incluyeSembrados`. `formato=csv` descarga la exportación para Excel (UI-JUN-02). *Con comisionista* = alguna ejecución del trimestre firmada por un comisionista. 403 sin el rol (queda en el log); 400 si `trimestres` no está entre 1 y 8. |
| POST | `/reportes/exportaciones` | JWT | Pendiente: PDF o CSV en segundo plano. El CSV del dashboard ya sale síncrono con `formato=csv`. |
| GET | `/reportes/exportaciones/{id}` | JWT | Descarga la exportación. |
| POST | `/admin/reportes/reproyectar` | JWT · administrador | Reconstruye un modelo de lectura. |

## Eventos consumidos (RabbitMQ, vhost `/soporte`)

| Evento | Publicador | Modelo de lectura que alimenta |
|---|---|---|
| `UsuarioRegistrado`, `PreferenciasActualizadas` | ms01 | Usuarios registrados y activos, solicitudes de reporte; intereses y nivel bursátil (`nivelExperiencia`, desde el 18-nov) para el dashboard de la junta. |
| `OrdenEstadoCambiado` | ms04 | Estado de las órdenes. |
| `OrdenEjecutada`, `OrdenEjecucionParcial` | ms05 | Transacciones y volumen operado. |
| `SaldoActualizado`, `PortafolioActualizado` | ms06 | Resumen de activos y P&G. |
| `ComisionLiquidada` | ms06 | Comisiones por fuente, mercado y comisionista. |
| `SuscripcionActivada`, `SuscripcionCancelada`, `PagoFallido` | ms11 | Ingresos por suscripciones y tipos de usuario. |

## Eventos publicados

Ninguno.

## Integraciones salientes (red backend)

| Servicio | Llamada | Para qué |
|---|---|---|
| ms02 | `GET /acciones/{ticker}` | Sector y mercado de cada acción (una vez por ticker). |
| ms01 | `GET /interno/usuarios/{id}/contacto` | Correo del usuario para el reporte mensual (HU-57). Devuelve `{ usuarioId, nombre, correo, telefono }`; 404 si no existe. |
| ms08 | `POST /interno/envios` | Envío del reporte mensual por correo (`{ canal: "correo", destino, asunto, mensaje }`). |

El reporte mensual no usa el bus: ms10 sigue sin publicar eventos. El contacto lo resuelve ms01 (ms10 no guarda datos de contacto) y el envío lo hace ms08, igual que el resto del sistema.

## Autenticación

inf01 valida el JWT con ms01 (`auth_request`) y entrega `X-Usuario-Id` y `X-Usuario-Roles`. Sin `X-Usuario-Id` se responde 401. Los errores siguen RFC 9457 (`application/problem+json`).

## Modelos de lectura (db01 · bd_reportes)

`evento_procesado` (inbox), `usuario`, `usuario_rol`, `interes_usuario`, `accion` (sector desde ms02 `GET /acciones/{ticker}`), `ejecucion`, `comision`, `movimiento_saldo`, `saldo`, `posicion`, `pyg_realizada` y `evento_suscripcion`. Un evento repetido no hace nada, y un saldo o una posición vieja no pisan la nueva (`ocurridoEn`).

El ingreso por suscripción se toma de `PRECIO_PLAN_MENSUAL` y `PRECIO_PLAN_ANUAL` (12 y 120 USD, los planes de ms11), porque E20 no trae el monto.

## Datos de demostración del dashboard

`python manage.py sembrar_junta` siembra tres trimestres con 126 usuarios, unas 340 ejecuciones y unas 35 suscripciones, todo con `sembrado=True`. `--rehacer` los regenera y `--borrar` los quita. Nunca aparecen en el reporte de un usuario, y el dashboard los excluye con `sembrados=false`.
