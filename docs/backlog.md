# Backlog — ms10 Reportes y Analítica

Tareas propias de este repositorio. Las globales y de interoperabilidad están en `ProyectoFinal/backlog.md`.

Estados: `[ ]` pendiente · `[~]` en curso · `[x]` hecho (con fecha).

## Hecho

- [x] 02-dic · **Reporte mensual (HU-57): no llegaba y ahora tiene el formato de los demás correos.**
  - **Por qué no llegaba:** el contenedor `ms10-reporte-mensual` (planificador del día 1 a las 09:00, hora de Bogotá) nunca se creó en la VPS. `inf04/scripts/instalar.sh` solo levantaba servicios con una imagen `acciones-ud/<servicio>:latest`, y este usa `acciones-ud/ms10`; el CD de ms10 solo recreaba `ms10` y `ms10-consumidor`. Arreglo: `instalar.sh` mira la imagen que declara cada servicio (inf04) y el CD de ms10 también recrea `ms10-reporte-mensual` (para que use el código nuevo).
  - **Formato:** el correo iba en texto plano. Ahora ms08 arma `POST /interno/envios` con la plantilla HTML de los avisos (la del correo de una orden ejecutada) y ms10 envía `titulo` ("Su reporte mensual de noviembre de 2026"), `enlace` (`/app/reportes`) y el asunto `Acciones UD: <título>`. El cuerpo trae el reporte: transacciones, compras, ventas, comisiones, ganancias y pérdidas, depósitos, retiros y saldo, con montos como en los avisos (`US$ 1.520,36`) y fechas `dd/mm/aaaa`.
  - Noviembre no se envió el 1-dic: tras desplegar, correr una vez `docker exec acciones-ud-ms10 python manage.py generar_reportes_mensuales` (idempotente por mes) lo envía a quienes lo activaron y tuvieron actividad.
- [x] 27-nov · **Reporte mensual automático (HU-57 · RF-30 · CU-18).** Modelo `suscripcion_reporte_mensual` (migración `0003`), `GET/PUT /reportes/usuario/suscripcion-mensual` para activar el envío, y el comando `generar_reportes_mensuales` que el scheduler corre al cerrar el mes: arma el reporte del mes con `usuario.reporte`, pide el contacto a ms01 (`GET /interno/usuarios/{id}/contacto`) y el envío a ms08 (`POST /interno/envios`, correo). Idempotente por mes, no envía si no hubo actividad y un usuario que falla no bloquea a los demás. 11 pruebas nuevas, Ruff y Pylint 10/10, cobertura 95 %. Rama `feat/ms10/reportes/reporte-mensual-automatico`. Apunte `2026-11-27-reporte-mensual-automatico.md`.

- [x] 18-nov · **Dashboard de la junta completo (escenario 9):** ingresos por fuente (usuarios solos, con comisionista, suscripciones y lo pagado a comisionistas), usuarios por mercado y sector, tipos de usuario por nivel bursátil (E02 `nivelExperiencia`, ms01) y con comisionista, transacciones por mercado de cada grupo, intereses de los usuarios nuevos del trimestre y exportación CSV (`formato=csv`, UI-JUN-02). Migración `0002`. Rama `feat/ms10/reportes/dashboard-junta-completo`. Apunte `2026-11-18-dashboard-junta-completo.md`.

- [x] 13-nov · Precios de los planes por defecto: 12,00 (mensual) y 120,00 (anual), los de ms11 (AUD-167); antes 9,99 y 99. Rama `fix/ms10/reportes/precios-planes-ms11`.
- [x] 16-oct · Esqueleto de Django 6.1.2, README, contratos iniciales, Dockerfile, salud y despliegue automático en la VPS.
- [x] 12-nov · **AUD-174 (S6-08):**
  - consumidor de `ms10.eventos` (`/soporte`) con inbox y modelos de lectura en `bd_reportes`;
  - `GET /reportes/usuario/resumen` en JSON y CSV para Excel;
  - OpenAPI con drf-spectacular;
  - Ruff, Pylint, `Makefile`, `calidad.yml` y Postman.

  Rama `feat/ms10/reportes/reporte-usuario-csv`. Apunte `2026-11-12-reporte-usuario-csv.md`.

- [x] 12-nov · **AUD-175 (S6-09):** `GET /reportes/junta/dashboard` (solo `JUNTA_DIRECTIVA`) y comando `sembrar_junta` con tres trimestres de datos de demostración. Rama `feat/ms10/reportes/dashboard-junta`. Apunte `2026-11-12-dashboard-junta.md`.

## Pendiente

- [ ] Sembrar en producción: `docker exec acciones-ud-ms10 python manage.py sembrar_junta`. Carlos (AUD-220) puede ajustar las cifras.
- [ ] P&G no realizada (valor de mercado de las posiciones) con la cotización de ms03/db04.
- [ ] `POST /reportes/exportaciones` asíncrono y PDF; generación en segundo plano para reportes grandes (HU-54 CA2). El CSV síncrono del dashboard ya está (`formato=csv`).
- [ ] Volver a sembrar en producción (`sembrar_junta --rehacer`) para que los datos de demostración traigan nivel y comisionista.
- [ ] Reporte del comisionista (HU-56): endpoints `/reportes/comisionista/{clientes,comisiones}` en ms10 (el frontend ya consume los de ms12).
- [ ] `POST /admin/reportes/reproyectar`.
- [ ] Lecturas pesadas contra la réplica db02.
