# Dashboard ejecutivo de la junta (AUD-175) — 12 nov 2026

## Decisiones

- **Trimestres naturales** (T1 = enero a marzo), los últimos N con el actual incluido, ordenados del más viejo al más nuevo. Por defecto N = 3, como pide el escenario 9; el máximo es 8.
- **Usuario activo:** el que en el trimestre tuvo al menos una ejecución o un depósito/retiro. **Registrados:** acumulado al cierre del trimestre. **Nuevos:** los que se registraron en ese trimestre.
- **Ingresos por fuente:**
  - comisiones: solo la `partePlataforma` de E18, porque la parte del comisionista no es ingreso de Acciones UD;
  - suscripciones: el precio del plan al activarse.

  Por mercado: las comisiones se ubican por el mercado de la orden (`ejecucion.mercado`).
- **Tipos de usuario:** premium (`premium_hasta` vigente al cierre) y básico, más el conteo por rol. El nivel de experiencia no viaja en los eventos, así que no se segmenta por él.
- **Intereses:** cuántos usuarios registrados tienen cada mercado o sector entre sus intereses (E02) al cierre del trimestre. Responde al "crecimiento por interés" de HU-55 CA1.
- **Tendencia:** variación porcentual del volumen y de los activos frente al trimestre anterior (`null` si el anterior es 0).
- **Permisos (HU-55 CA2):** solo `JUNTA_DIRECTIVA`, que viene en `X-Usuario-Roles` de inf01. El intento denegado queda en el log con `WARNING` (`reportes.acceso`), así que la tubería de logs de ms14 lo recoge.
- **Datos sembrados:**
  - el comando `sembrar_junta` usa una semilla fija y UUID derivados, con `sembrado=True`;
  - crece de trimestre en trimestre (28 → 41 → 57 usuarios nuevos) para que se vea la tendencia;
  - el dashboard los incluye por defecto y lo dice con `incluyeSembrados`; con `sembrados=false` muestra solo los datos reales.
- **Sin pandas:** las agregaciones se hacen con el ORM de Django (`Count`, `Sum(F*F)`). Para este volumen no hace falta una dependencia de 40 MB en una imagen con límite de 192 MB.

## Verificación

- `make calidad`: Ruff, Pylint 10/10, **27 pruebas** y cobertura del **94 %**.
- Prueba de agregación con datos conocidos (`test_metricas_por_trimestre_con_datos_conocidos`), de permisos (401, 403 con log, 400) y de sembrado (sin duplicar, `--rehacer` y `--borrar`).
- En local, con los datos sembrados: 2026-T2 con 28 registrados y 43 transacciones; T3 con 69 y 85; T4 con 126 y 216. Postman: 8/8.
