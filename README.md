# ms10 — Reportes y Analítica

Microservicio de **Acciones UD**, plataforma web de day trading del proyecto final de *Diseño Arquitectural de Software y Patrones* (Universidad Distrital).

| Campo | Valor |
|---|---|
| ID | ms10 |
| Dominio | Transparencia |
| Lenguaje / framework | Python · Django |
| Almacenamiento | db01 PostgreSQL (`bd_reportes`) · db02 réplica · db03 MongoDB (lectura de series) |
| Contratos | [contratos.md](contratos.md) (borrador) |
| Estado | Esqueleto del framework inicializado; sin lógica de negocio |

## Qué hace

Atiende **todas las consultas de lectura pesada**: reportes de usuario y de comisionista, y el dashboard de la junta directiva, sin cargar a los servicios transaccionales.

- Modelos de lectura (CQRS) alimentados por eventos: transacciones, comisiones, usuarios, por mercado y por sector.
- Reporte del usuario: ganancias y pérdidas en el periodo, resumen de activos, transacciones y comisiones pagadas.
- Reporte del comisionista: portafolio por cliente y comisiones.
- Reporte mensual automático para quien lo solicitó (con comisiones del comisionista y de Acciones UD).
- Dashboard de la junta: usuarios activos y registrados en tres trimestres, ingresos por fuente y mercado, volumen operado, tendencias por mercado y sector, y tipos de usuario.
- Exportación a PDF y CSV, programada o bajo demanda.
- Reconstrucción de un modelo de lectura reprocesando eventos.

## Para qué lo hace

Un reporte trimestral que cruza órdenes, comisiones y usuarios requiere joins y agregaciones costosas. Si se hiciera sobre las bases de ms04 o ms06, frenaría la creación de órdenes y obligaría a consultar bases de otros servicios. ms10 aplica **CQRS**: mantiene sus propios modelos de lectura, desnormalizados para cada reporte y alimentados por eventos, de modo que la analítica nunca compite con las transacciones.

## Cómo lo hace

**Stack previsto**

- Django para la API, los modelos de lectura y la programación de reportes.
- pandas para las agregaciones por trimestre, mercado y sector.
- WeasyPrint o ReportLab para PDF; matplotlib o Plotly para gráficos.
- Consumidor de RabbitMQ en el vhost `/soporte`.

**Proyecciones:** cada evento consumido actualiza una o varias tablas de `bd_reportes` pensadas para un caso de uso (por ejemplo, "comisiones por comisionista y mes"). Cada reporte indica **hasta qué momento está actualizado** (consistencia eventual explícita).

**Reproyección:** si cambia la definición de un reporte, `POST /admin/reportes/reproyectar` reconstruye el modelo reprocesando los eventos.

**Consultas pesadas:** se dirigen a la réplica (db02), nunca al primario.

**Datos**

| Almacén | Contenido |
|---|---|
| db01 · `bd_reportes` | modelos de lectura desnormalizados |
| db02 | consultas pesadas sobre la réplica |
| db03 | series de mercado de ms03 (lectura) |

**Eventos**

- Consume: `OrdenEjecutada`, `OrdenEjecucionParcial`, `OrdenEstadoCambiado`, `ComisionLiquidada`, `SaldoActualizado`, `PortafolioActualizado`, `UsuarioRegistrado`, `PreferenciasActualizadas`, `SuscripcionActivada`, `SuscripcionCancelada`, `PagoFallido` (vhost `/soporte`).
- Publica: ninguno.

**Principios de diseño**

| Principio | Qué facilita |
|---|---|
| CQRS | Un reporte pesado no ralentiza la creación de órdenes. |
| Modelos desnormalizados por caso de uso | El dashboard no requiere joins entre bases de otros servicios. |
| Consistencia eventual explícita | Cada reporte indica hasta cuándo está actualizado. |
| Reconstrucción desde eventos | Si cambia un reporte, se reproyecta. |

## Pendientes

- El mapa general del catálogo (1.5) no lista db03 para ms10, pero la Figura 2 y la tabla de db03 sí. Hay que confirmarlo en el catálogo.

## Ejecución local

Esqueleto generado con `django-admin startproject config .` (Django 6.1.2) y la app `reportes`.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py test        # pruebas
python manage.py runserver   # levanta el servicio en http://localhost:8000
```

Requiere Python 3.12 o superior. Por ahora usa SQLite; la conexión a db01 (PostgreSQL) se configura al implementar.

## Referencias

- Catálogo de arquitectura, sección 5.3.
- [contratos.md](contratos.md)

## Licencia

Software propietario. © 2026 Daniel Mateo Ballesteros Molina, Carlos Alberto Barriga Gamez, Laura Culma y Alejandro Nuñez. Todos los derechos reservados.

No se permite usar, copiar, modificar, distribuir ni desplegar este código sin autorización escrita de los titulares. El docente y los evaluadores de la Universidad Distrital pueden consultarlo y ejecutarlo para revisarlo y calificarlo. Las dependencias de terceros conservan sus propias licencias. Las condiciones completas están en [`LICENSE`](LICENSE).
