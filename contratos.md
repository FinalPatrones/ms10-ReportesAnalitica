# Contratos — ms10 Reportes y Analítica

> **Estado (12-nov):** implementados el consumo de eventos con inbox, los modelos de lectura y `GET /reportes/usuario/resumen` (JSON y CSV, AUD-174). La especificación OpenAPI se genera desde el código en `/docs/openapi.json`. Los demás endpoints siguen pendientes.

**Convenciones de rutas**

- Las rutas públicas se exponen como `/api/<ruta>` a través de inf01 (Nginx) y requieren el JWT emitido por ms01.

## Endpoints REST

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/reportes/usuario/resumen?desde=&hasta=&formato=` | JWT | **Implementado.** P&G realizada, activos actuales, transacciones, comisiones y depósitos/retiros del periodo (por defecto, 90 días; máximo, 2 años). `datosHasta` = `ocurridoEn` del último evento proyectado. `formato=csv`: CSV para Excel (UTF-8 con BOM, `;`, coma decimal) con `Content-Disposition`. 400/401 en RFC 9457. |
| GET | `/reportes/usuario/comisiones` | JWT | Comisiones pagadas con desglose. |
| GET | `/reportes/comisionista/clientes` | JWT · comisionista | Portafolio por cliente. |
| GET | `/reportes/comisionista/comisiones` | JWT · comisionista | Comisiones del comisionista. |
| GET | `/reportes/junta/dashboard?trimestres=3` | JWT · junta directiva | Métricas de negocio para la junta. |
| POST | `/reportes/exportaciones` | JWT | Genera un PDF o CSV. |
| GET | `/reportes/exportaciones/{id}` | JWT | Descarga la exportación. |
| POST | `/admin/reportes/reproyectar` | JWT · administrador | Reconstruye un modelo de lectura. |

## Eventos consumidos (RabbitMQ, vhost `/soporte`)

| Evento | Publicador | Modelo de lectura que alimenta |
|---|---|---|
| `UsuarioRegistrado`, `PreferenciasActualizadas` | ms01 | Usuarios registrados y activos, solicitudes de reporte. |
| `OrdenEstadoCambiado` | ms04 | Estado de las órdenes. |
| `OrdenEjecutada`, `OrdenEjecucionParcial` | ms05 | Transacciones y volumen operado. |
| `SaldoActualizado`, `PortafolioActualizado` | ms06 | Resumen de activos y P&G. |
| `ComisionLiquidada` | ms06 | Comisiones por fuente, mercado y comisionista. |
| `SuscripcionActivada`, `SuscripcionCancelada`, `PagoFallido` | ms11 | Ingresos por suscripciones y tipos de usuario. |

## Eventos publicados

Ninguno.

## Autenticación

inf01 valida el JWT con ms01 (`auth_request`) y entrega `X-Usuario-Id` y `X-Usuario-Roles`. Sin `X-Usuario-Id` se responde 401. Los errores siguen RFC 9457 (`application/problem+json`).

## Modelos de lectura (db01 · bd_reportes)

`evento_procesado` (inbox), `usuario`, `usuario_rol`, `interes_usuario`, `accion` (sector desde ms02 `GET /acciones/{ticker}`), `ejecucion`, `comision`, `movimiento_saldo`, `saldo`, `posicion`, `pyg_realizada` y `evento_suscripcion`. Un evento repetido no hace nada, y un saldo o una posición vieja no pisan la nueva (`ocurridoEn`).

El ingreso por suscripción se toma de `PRECIO_PLAN_MENSUAL` y `PRECIO_PLAN_ANUAL` (9,99 y 99), porque E20 no trae el monto.
