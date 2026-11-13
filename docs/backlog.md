# Backlog — ms10 Reportes y Analítica

Tareas propias de este repositorio. Las globales y de interoperabilidad están en `ProyectoFinal/backlog.md`.

Estados: `[ ]` pendiente · `[~]` en curso · `[x]` hecho (con fecha).

## Hecho

- [x] 16-oct · Esqueleto de Django 6.1.2, README, contratos iniciales, Dockerfile, salud y despliegue automático en la VPS.
- [x] 12-nov · **AUD-174 (S6-08):**
  - consumidor de `ms10.eventos` (`/soporte`) con inbox y modelos de lectura en `bd_reportes`;
  - `GET /reportes/usuario/resumen` en JSON y CSV para Excel;
  - OpenAPI con drf-spectacular;
  - Ruff, Pylint, `Makefile`, `calidad.yml` y Postman.

  Rama `feat/ms10/reportes/reporte-usuario-csv`. Apunte `2026-11-12-reporte-usuario-csv.md`.

## Pendiente

- [ ] AUD-175 (S6-09): `GET /reportes/junta/dashboard` y datos sembrados de tres trimestres.
- [ ] P&G no realizada (valor de mercado de las posiciones) con la cotización de ms03/db04.
- [ ] `POST /reportes/exportaciones` y PDF; generación en segundo plano para reportes grandes (HU-54 CA2).
- [ ] Reporte del comisionista (HU-56) y reporte mensual automático (HU-57).
- [ ] `POST /admin/reportes/reproyectar`.
- [ ] Lecturas pesadas contra la réplica db02.
