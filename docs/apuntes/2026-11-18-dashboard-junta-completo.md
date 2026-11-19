# Dashboard de la junta completo (escenario 9)

18-nov-2026 · rama `feat/ms10/reportes/dashboard-junta-completo`

## Qué faltaba frente al enunciado

El escenario 9 pide, además de lo que ya había (AUD-175): ingresos por fuente separando las comisiones de usuarios que operan solos de las de operaciones con comisionista; usuarios y transacciones por mercado y sector; tipos de usuario (principiantes o experimentados, cuántos tienen comisionista y transacciones por mercado de cada grupo); crecimiento de usuarios nuevos por interés; y una exportación (UI-JUN-02).

## Qué se hizo

- `ingresos.porFuente`: `usuarios` (parte de la plataforma en comisiones sin comisionista), `conComisionista` (parte de la plataforma cuando firmó un comisionista), `suscripciones` y `pagadoComisionistas` (el 40 %, informativo: no es ingreso de la plataforma). Sale de `Comision.comisionista_id`, que ya llegaba en E18.
- `porMercado[].usuarios` y `porSector[].usuarios`: usuarios distintos que operaron.
- `tiposUsuario.porNivel`: PRINCIPIANTE, INTERMEDIO, AVANZADO y SIN_DATO. El nivel no viajaba en ningún evento: ms01 lo agrega a `PreferenciasActualizadas` (E02) desde la rama `feat/ms01/perfil/nivel-en-preferencias`. Nuevo campo `Usuario.nivel_experiencia` (migración `0002`). Si E02 llega antes que E01 se crea el usuario con la fecha de E02 y E01 la corrige.
- `tiposUsuario.conComisionista`: usuarios con alguna ejecución del trimestre firmada por un comisionista (`Ejecucion.comisionista_id`). Se eligió esta definición porque ms10 no recibe los eventos de asociación de ms12 y no hace falta tocar los enlaces de inf02.
- `tiposUsuario.transaccionesPorGrupo`: transacciones por mercado de cada grupo (los tres niveles, SIN_DATO, CON_COMISIONISTA y SIN_COMISIONISTA).
- `nuevosPorInteres`: intereses de los usuarios registrados en el trimestre.
- `formato=csv`: exportación del dashboard para Excel (BOM, `;`, coma decimal), con la tabla de indicadores por trimestre y el detalle por mercado, sector, grupo e interés.
- `sembrar_junta`: los usuarios de demostración traen nivel y uno de cada cinco opera con comisionista (reparto 60/40).

## Verificación

`make calidad`: compileall, Ruff, Pylint 10/10, 30 pruebas, cobertura 95 % (`junta.py` 99 %). `makemigrations --check`: sin cambios pendientes.

## Pendiente

Volver a sembrar en producción (`sembrar_junta --rehacer`); hasta que los usuarios reales vuelvan a guardar su nivel o intereses, cuentan como SIN_DATO.
