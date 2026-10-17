# Contratos — ms10 Reportes y Analítica

> **Estado: borrador.** Solo se enuncian los endpoints y eventos que debe tener el servicio. Los esquemas de petición y respuesta, los códigos de error y el versionado se definirán durante el desarrollo.

**Convenciones de rutas**

- Las rutas públicas se exponen como `/api/<ruta>` a través de inf01 (Nginx) y requieren el JWT emitido por ms01.

## Endpoints REST

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/reportes/usuario/resumen?desde=&hasta=` | JWT | Ganancias y pérdidas, activos y transacciones. |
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
