# Manual técnico — ms10: Reportes y Analítica

## 1. Descripción general

**ms10** proporciona reportes personales y analítica ejecutiva de **Acciones UD** a partir de modelos de lectura propios. Consume eventos de identidad, trading, portafolio y suscripciones para construir vistas consultables sin leer las bases transaccionales de otros microservicios.

Sus funciones son generar resumen del usuario en JSON/CSV, presentar un dashboard trimestral para junta directiva y administrar la suscripción a un resumen mensual enviado por correo. La información refleja los eventos recibidos y conserva un indicador `datosHasta` para contextualizar su actualización.

## 2. Tecnologías y arquitectura interna

| Tecnología | Uso |
|---|---|
| Python 3.13, Django 6.1.2 | Runtime Docker, ORM y migraciones |
| Django REST Framework | API JSON |
| drf-spectacular | OpenAPI y Swagger UI |
| PostgreSQL, psycopg, dj-database-url | Proyecciones en `bd_reportes` |
| SQLite | Alternativa local predeterminada |
| Pika / RabbitMQ | Consumo de eventos de `/soporte` |
| httpx | Catálogo ms02, contacto ms01 y envío ms08 |
| Decimal y CSV | Cálculos monetarios y exportaciones |
| Ruff, Pylint, coverage | Calidad y cobertura |

Las dependencias de [requirements.txt](requirements.txt) se complementan con [requirements-dev.lock](requirements-dev.lock) para el entorno reproducible de calidad.

| Ruta | Responsabilidad |
|---|---|
| [config](config) | Configuración Django y publicación de rutas |
| [reportes/models.py](reportes/models.py) | Modelos de lectura e inbox |
| [reportes/proyecciones.py](reportes/proyecciones.py) | Aplicación de eventos |
| [reportes/consumidor.py](reportes/consumidor.py), [reportes/evento.py](reportes/evento.py) | Recepción y contrato de entrada |
| [reportes/usuario.py](reportes/usuario.py) | Resumen personal, periodos y CSV |
| [reportes/junta.py](reportes/junta.py) | Agregaciones trimestrales |
| [reportes/mensual.py](reportes/mensual.py) | Generación y aviso del mes cerrado |
| [reportes/catalogo.py](reportes/catalogo.py) | Enriquecimiento de activo/mercado/sector desde ms02 |
| [reportes/acceso.py](reportes/acceso.py), [reportes/views.py](reportes/views.py) | Identidad, permisos y endpoints |
| [reportes/management/commands](reportes/management/commands) | Consumidor, reporte mensual y datos de demostración |
| [reportes/migrations](reportes/migrations), [reportes/tests](reportes/tests) | Esquema y pruebas |

Se aplica **CQRS** con proyecciones persistentes: la base local es una representación de lectura, no el libro autoritativo. El inbox registra el evento en la misma transacción que su proyección. Los identificadores externos no tienen claves foráneas entre servicios para permitir recepción independiente del orden de llegada.

```mermaid
flowchart LR
    E[Eventos de la plataforma] --> Q[RabbitMQ /soporte]
    Q --> C[Consumidor y proyecciones]
    C --> D[(bd_reportes)]
    C --> M[ms02: catálogo]
    U[Usuario / junta vía inf01] --> A[API reportes]
    A --> D
    S[Programador externo] --> T[Comando mensual]
    T --> D
    T --> I[ms01: correo]
    T --> N[ms08: envío]
```

## 3. Configuración e instalación

| Variable | Predeterminado / función |
|---|---|
| `DATABASE_URL` | SQLite local; PostgreSQL `bd_reportes` en despliegue |
| `DJANGO_SECRET_KEY` | Suministrar secreto propio; no utilizar el valor de desarrollo |
| `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | `1`, `localhost,127.0.0.1`; producción con debug `0` |
| `RABBITMQ_URL_SOPORTE` | URL completa con prioridad sobre partes |
| `RABBITMQ_USER`, `RABBITMQ_PASSWORD` | Usuario `ms10`, contraseña vacía |
| `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_VHOST` | `localhost`, `5672`, `soporte` |
| `RABBITMQ_COLA`, `RABBITMQ_PREFETCH` | `ms10.eventos`, `10` |
| `MS02_URL`, `MS02_TIMEOUT_SEGUNDOS` | `http://ms02:8000`, `3` |
| `MS01_URL`, `MS08_URL` | `http://ms01:8080`, `http://ms08:3000` |
| `MENSUAL_TIMEOUT_SEGUNDOS` | `5` |
| `PRECIO_PLAN_MENSUAL`, `PRECIO_PLAN_ANUAL` | `12.00`, `120.00`; reconocimiento analítico por activación |
| `MS10_MIGRAR` | Entrypoint: `1` por defecto; consumidor con `0` |
| `LOG_LEVEL` | `INFO` |

HTTP utiliza 8000 en el contenedor y `runserver`; CD e integración referencian 8110 en el host. Se requiere Python 3.13 y una base disponible. El consumidor necesita vhost, cola, bindings y permisos preparados en infraestructura. Para los reportes mensuales se necesitan ms01 y ms08.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
$env:DJANGO_SECRET_KEY = $env:MS10_LOCAL_DJANGO_SECRET
python manage.py migrate
python manage.py runserver 127.0.0.1:8000

# Otra terminal con la misma configuración
python manage.py consumir_eventos
```

Las migraciones crean proyecciones e inbox; sin eventos el reporte refleja ausencia de datos. No se debe presentar una base recién migrada como una copia reconciliada de los libros de origen.

```powershell
docker build -t acciones-ud/ms10:local .
docker run -d --name ms10 -p 127.0.0.1:8110:8000 --env-file <archivo-env-seguro> acciones-ud/ms10:local
docker run -d --name ms10-consumidor --env-file <archivo-env-seguro> -e MS10_MIGRAR=0 acciones-ud/ms10:local python manage.py consumir_eventos
```

[Dockerfile](Dockerfile) usa Python 3.13 slim, UID 1001 y Gunicorn con dos workers. [docker-entrypoint.sh](docker-entrypoint.sh) migra antes de ejecutar el comando si la bandera está activa. Web y consumidor necesitan la misma base PostgreSQL; configurar URL de red Docker accesibles y evitar migraciones paralelas. El Compose se mantiene en inf04.

## 4. Funcionamiento y persistencia

### Proyecciones

El consumidor valida cada sobre y proyecta en una transacción junto con `EventoProcesado`. Una reentrega del mismo identificador no repite el efecto. También se registran eventos sin manejador analítico para reflejar su lectura en el indicador de actualización.

- Registro y preferencias mantienen usuario, roles, nivel e intereses.
- Las ejecuciones se deduplican además por identificador de ejecución y conservan cantidad, precio, lado, propietario y comisionista.
- Las comisiones conservan base, porcentaje y partes de plataforma/comisionista.
- Los eventos de saldo crean movimiento y actualizan el último saldo; los de portafolio actualizan posición y pueden registrar PyG realizada.
- Saldo y posición comparan fechas para que un evento más antiguo no sobrescriba la proyección actual. Esta protección no equivale a una garantía global de orden para todos los tipos.
- La activación de suscripción reconoce el precio configurado del plan; cancelaciones y pagos fallidos reconocen cero en ese registro. No se infiere una conciliación real con pagos bancarios.

El catálogo de acción se consulta a ms02 fuera de la transacción de proyección y se conserva localmente. No hay consultas directas a bases ajenas.

### Resumen del usuario

Filtra transacciones, comisiones, movimientos de dinero y PyG realizada por el periodo. Incluye las últimas posiciones y saldo conocidos, que son fotografías actuales de la proyección, no reconstrucciones históricas exactas al cierre solicitado.

Las fechas `desde` y `hasta` son inclusivas a nivel de día UTC; se convierten en intervalo desde medianoche inicial hasta medianoche posterior al final. El periodo predeterminado parte de noventa días antes de la fecha final; se rechazan fechas invertidas o más de 731 días de separación.

`datosHasta` es el máximo `ocurridoEn` de los eventos procesados. No representa una medición de lag ni demuestra que se hayan recibido todos los eventos anteriores.

El CSV usa UTF-8 con BOM, separador punto y coma y coma decimal para Excel en español. El servidor ofrece JSON o CSV; no declara una exportación PDF en este endpoint.

### Dashboard y reporte mensual

El dashboard agrega de uno a ocho trimestres, tres por defecto: usuarios registrados/nuevos/activos, operaciones, volumen, ingresos por fuentes y mercados, sectores, perfiles e intereses, con variaciones frente al trimestre previo. Los datos de demostración están marcados `sembrado`; se pueden excluir con `sembrados=false` y el resultado informa su inclusión.

El usuario activa o desactiva su reporte mensual. Un programador externo invoca `generar_reportes_mensuales`: selecciona el mes calendario anterior, omite suscriptores que ya tienen ese periodo marcado y usuarios sin actividad, consulta correo en ms01 y pide el resumen textual por correo a ms08. No adjunta un PDF ni aplica selección de canales del usuario en esa implementación.

Después de que ms08 acepta el envío se actualiza `ultimo_periodo`. Los fallos de contacto/envío permiten reintento en una corrida posterior sin detener a otros usuarios. Esa marca evita repeticiones secuenciales normales, pero no constituye una transacción distribuida con el proveedor: no ejecutar corridas simultáneas ni asumir exactamente una vez ante caída entre envío y actualización.

| Tabla | Contenido |
|---|---|
| `evento_procesado` | Inbox e instante de evento |
| `usuario`, `usuario_rol`, `interes_usuario` | Perfil analítico |
| `accion` | Réplica de catálogo |
| `ejecucion`, `comision`, `movimiento_saldo` | Hechos de actividad financiera |
| `saldo`, `posicion`, `pyg_realizada` | Últimas proyecciones y resultados |
| `evento_suscripcion` | Activación, cancelación o pago fallido |
| `suscripcion_reporte_mensual` | Opt-in y último periodo aceptado para envío |

## 5. Comunicación e integraciones

| Método | Ruta | Función |
|---|---|---|
| GET | `/reportes/usuario/resumen` | Resumen propio; `desde`, `hasta`, `formato=json\|csv` |
| GET, PUT | `/reportes/usuario/suscripcion-mensual` | Consultar o cambiar `{activo: true\|false}` |
| GET | `/reportes/junta/dashboard` | Junta; `trimestres`, `sembrados`, `formato=json\|csv` |
| GET | `/salud` | Estado básico del proceso |
| GET | `/docs/openapi.json` | Especificación generada |
| Navegador | `/docs/` | Swagger UI |

Las alternativas en la tabla representan valores, no texto literal. inf01 publica bajo `/api` y la documentación usa su prefijo reenviado. Los esquemas se anotan en [reportes/views.py](reportes/views.py); referencia escrita en [contratos.md](contratos.md).

### Eventos y HTTP saliente

Consume de `ms10.eventos` en `/soporte`: `UsuarioRegistrado`, `PreferenciasActualizadas`, `OrdenEjecutada`, `OrdenEjecucionParcial`, `ComisionLiquidada`, `SaldoActualizado`, `PortafolioActualizado`, `SuscripcionActivada`, `SuscripcionCancelada` y `PagoFallido`. Los eventos sin manejador pueden registrarse en inbox sin alimentar un modelo de negocio. ms10 no publica un evento de salida mediante outbox en esta implementación.

Los clientes HTTP consultan `GET /acciones/{ticker}` en ms02, `GET /interno/usuarios/{id}/contacto` en ms01 y envían `POST /interno/envios` a ms08. Los datos de contacto se resuelven para el envío y no forman parte del modelo analítico persistente.

## 6. Seguridad y tolerancia a fallos

La autenticación JWT ocurre en inf01 y ms01. DRF configura autenticación y permisos predeterminados vacíos; las vistas comprueban identidad UUID desde `X-Usuario-Id` y roles de `X-Usuario-Roles`. Proteger la red directa y permitir únicamente al gateway establecer esas cabeceras.

El reporte personal utiliza siempre el usuario autenticado. El dashboard exige específicamente `JUNTA_DIRECTIVA`; una denegación se registra. Las respuestas del usuario y exportaciones establecen `Cache-Control: no-store`.

Los errores de acceso/periodo se representan como RFC 9457 (`application/problem+json`): 400 datos, 401 identidad y 403 rol. Configurar secreto Django propio, debug desactivado y hosts explícitos. Los secretos de base, bus y dependencias deben proceder del entorno seguro.

La proyección e inbox son atómicos en la base local. Los reintentos del consumidor permiten retomar tras fallos sin repetir el mismo evento; mensajes inválidos se gestionan por la ruta de rechazo de mensajería. Las fechas de saldo/posición protegen esas vistas frente a llegada tardía. La consistencia con los productores es eventual y depende de bindings, continuidad de consumo y política de retención.

El endpoint `/salud` devuelve un JSON fijo: no comprueba RabbitMQ, actualización de proyecciones o aceptación del reporte mensual. Estos procesos requieren supervisión aparte.

## 7. Pruebas, operación y mantenimiento

```powershell
python -m compileall -q config reportes
python -m ruff check .
python -m pylint config reportes --ignore=tests,migrations
python -m coverage run manage.py test
python -m coverage report
```

[Makefile](Makefile) agrupa controles con `make calidad`, `make lint`, `make pruebas` e integración Newman. La configuración de cobertura exige el umbral del proyecto del 80 %. Las pruebas cubren proyecciones, periodos/CSV, dashboard, acceso y generación mensual. La colección [Postman](postman/ms10-reportes.postman_collection.json) requiere un servidor y proyecciones de prueba preparados.

```powershell
# Ejecutar desde un scheduler externo, normalmente al cerrar el mes
python manage.py generar_reportes_mensuales
# Fecha de referencia: el comando informa el mes anterior a esa fecha
python manage.py generar_reportes_mensuales --fecha 2026-12-01
curl.exe -f http://localhost:8110/salud
```

Los comandos de siembra generan demostraciones; usar solo entornos identificados y revisar `incluyeSembrados`. El CI ejecuta calidad y CD recrea procesos de despliegue según [.github/workflows](.github/workflows).

| Síntoma | Revisión |
|---|---|
| Reporte vacío | Verificar base, eventos y sus bindings; migrar no importa históricos |
| Saldo difiere de ms06 | Revisar retraso y eventos recibidos; ms06 sigue siendo la autoridad |
| Sector vacío/desconocido | Revisar catálogo ms02 y enriquecimiento local |
| Dashboard devuelve 403 | Verificar rol JUNTA_DIRECTIVA recibido del gateway |
| Ingresos de planes difieren de cobros | Revisar precios configurados y activaciones; son reconocimiento analítico |
| No llega mensual | Verificar opt-in, actividad del mes, scheduler, correo ms01 y ms08 |
| Mensual duplicado | Revisar concurrencia de corridas y caída tras aceptación de envío |
| CSV se interpreta mal | Abrir respetando UTF-8 BOM, `;` y configuración decimal |
| Salud OK pero datos antiguos | Revisar consumidor, cola, DLQ e indicador de eventos, no solo HTTP |

Respaldar proyecciones, inbox y preferencias mensuales conjuntamente. Una reconstrucción requiere una fuente de eventos con retención suficiente; la base de lectura no conserva por sí sola un log completo de todos los cuerpos recibidos. Coordinar replay y deduplicación sin borrar indiscriminadamente inbox. Validar reportes contra productores y controlar cambios de parámetros de reconocimiento para no reinterpretar datos sin trazabilidad.

Manual elaborado por lectura del código, pruebas y configuración; no se ejecutaron instalaciones ni pruebas.
