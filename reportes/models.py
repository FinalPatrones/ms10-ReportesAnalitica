"""Modelos de lectura de ms10 (CQRS) en db01 · bd_reportes.

Se llenan solo con eventos de ``/soporte`` (``proyecciones.py``); ms10 nunca consulta las
bases de otros servicios. Los identificadores de otros servicios (usuario, orden) son UUID
sin llave foránea: los eventos llegan sin orden garantizado.

``sembrado`` marca los datos de demostración del dashboard de la junta (comando
``sembrar_junta``): nunca se mezclan con el reporte de un usuario real.
"""

from django.db import models


class EventoProcesado(models.Model):
    """Inbox: un ``eventId`` se proyecta una sola vez."""

    event_id = models.UUIDField(primary_key=True)
    tipo = models.CharField(max_length=60)
    ocurrido_en = models.DateTimeField()
    procesado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'evento_procesado'
        indexes = [models.Index(fields=['ocurrido_en'], name='evento_ocurrido_idx')]


class Usuario(models.Model):
    """Usuario registrado (E01), su vigencia premium (E20/E21) y su nivel bursátil (E02)."""

    usuario_id = models.UUIDField(primary_key=True)
    registrado_en = models.DateTimeField()
    premium_hasta = models.DateTimeField(null=True, blank=True)
    # PRINCIPIANTE, INTERMEDIO o AVANZADO (E02 desde el 18-nov); vacío si aún no llegó.
    nivel_experiencia = models.CharField(max_length=15, blank=True, default='')
    sembrado = models.BooleanField(default=False)

    class Meta:
        db_table = 'usuario'


class UsuarioRol(models.Model):
    usuario = models.ForeignKey(Usuario, on_delete=models.CASCADE, related_name='roles')
    rol = models.CharField(max_length=30)

    class Meta:
        db_table = 'usuario_rol'
        constraints = [models.UniqueConstraint(fields=['usuario', 'rol'], name='usuario_rol_unico')]


class InteresUsuario(models.Model):
    """Foto de intereses de E02 (se reemplaza completa en cada evento)."""

    class Tipo(models.TextChoices):
        MERCADO = 'MERCADO'
        SECTOR = 'SECTOR'

    usuario_id = models.UUIDField()
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    codigo = models.CharField(max_length=30)
    desde = models.DateTimeField()

    class Meta:
        db_table = 'interes_usuario'
        constraints = [models.UniqueConstraint(fields=['usuario_id', 'tipo', 'codigo'], name='interes_unico')]


class Accion(models.Model):
    """Ticker → mercado y sector, consultado a ms02 una vez y guardado."""

    ticker = models.CharField(max_length=12, primary_key=True)
    mercado = models.CharField(max_length=10)
    sector = models.CharField(max_length=40)
    empresa = models.CharField(max_length=120, blank=True)

    class Meta:
        db_table = 'accion'


class Ejecucion(models.Model):
    """Una ejecución de una orden (E12/E13): base de transacciones y volumen."""

    ejecucion_id = models.CharField(max_length=64, unique=True)
    orden_id = models.UUIDField()
    usuario_id = models.UUIDField()
    comisionista_id = models.UUIDField(null=True, blank=True)
    mercado = models.CharField(max_length=10)
    ticker = models.CharField(max_length=12)
    lado = models.CharField(max_length=10)
    cantidad = models.DecimalField(max_digits=18, decimal_places=6)
    precio = models.DecimalField(max_digits=18, decimal_places=4)
    ejecutada_en = models.DateTimeField()
    sembrado = models.BooleanField(default=False)

    class Meta:
        db_table = 'ejecucion'
        indexes = [
            models.Index(fields=['usuario_id', 'ejecutada_en'], name='ejecucion_usuario_idx'),
            models.Index(fields=['ejecutada_en'], name='ejecucion_fecha_idx'),
            models.Index(fields=['orden_id'], name='ejecucion_orden_idx'),
        ]

    @property
    def monto(self):
        return self.cantidad * self.precio


class Comision(models.Model):
    """Comisión cobrada por una ejecución (E18)."""

    event_id = models.UUIDField(unique=True)
    orden_id = models.UUIDField()
    usuario_id = models.UUIDField()
    comisionista_id = models.UUIDField(null=True, blank=True)
    base = models.DecimalField(max_digits=20, decimal_places=4)
    porcentaje = models.DecimalField(max_digits=6, decimal_places=2)
    total = models.DecimalField(max_digits=18, decimal_places=2)
    parte_plataforma = models.DecimalField(max_digits=18, decimal_places=2)
    parte_comisionista = models.DecimalField(max_digits=18, decimal_places=2)
    ocurrido_en = models.DateTimeField()
    sembrado = models.BooleanField(default=False)

    class Meta:
        db_table = 'comision'
        indexes = [models.Index(fields=['usuario_id', 'ocurrido_en'], name='comision_usuario_idx')]


class MovimientoSaldo(models.Model):
    """Movimiento de dinero (E16): depósitos, retiros, compras, ventas y reversos."""

    movimiento_id = models.UUIDField(unique=True)
    usuario_id = models.UUIDField()
    tipo = models.CharField(max_length=30)
    monto = models.DecimalField(max_digits=20, decimal_places=2)
    orden_id = models.UUIDField(null=True, blank=True)
    ocurrido_en = models.DateTimeField()

    class Meta:
        db_table = 'movimiento_saldo'
        indexes = [models.Index(fields=['usuario_id', 'ocurrido_en'], name='movimiento_usuario_idx')]


class Saldo(models.Model):
    """Último saldo conocido (E16); un evento viejo no pisa uno nuevo."""

    usuario_id = models.UUIDField(primary_key=True)
    disponible = models.DecimalField(max_digits=20, decimal_places=2)
    reservado = models.DecimalField(max_digits=20, decimal_places=2)
    moneda = models.CharField(max_length=3, default='USD')
    actualizado_en = models.DateTimeField()

    class Meta:
        db_table = 'saldo'


class Posicion(models.Model):
    """Última posición conocida por usuario y ticker (E17)."""

    usuario_id = models.UUIDField()
    ticker = models.CharField(max_length=12)
    mercado = models.CharField(max_length=10)
    cantidad = models.DecimalField(max_digits=18, decimal_places=6)
    costo_promedio = models.DecimalField(max_digits=18, decimal_places=4)
    actualizado_en = models.DateTimeField()

    class Meta:
        db_table = 'posicion'
        constraints = [models.UniqueConstraint(fields=['usuario_id', 'ticker'], name='posicion_unica')]


class PygRealizada(models.Model):
    """Resultado de una venta (``pygRealizada`` de E17)."""

    event_id = models.UUIDField(unique=True)
    usuario_id = models.UUIDField()
    orden_id = models.UUIDField(null=True, blank=True)
    ticker = models.CharField(max_length=12)
    resultado = models.DecimalField(max_digits=20, decimal_places=2)
    ocurrido_en = models.DateTimeField()

    class Meta:
        db_table = 'pyg_realizada'
        indexes = [models.Index(fields=['usuario_id', 'ocurrido_en'], name='pyg_usuario_idx')]


class SuscripcionReporteMensual(models.Model):
    """Usuarios que activaron el reporte mensual automático (HU-57 · RF-30 · CU-18).

    El planificador (``generar_reportes_mensuales``) recorre los que tienen ``activo=True``,
    arma el reporte del mes y pide a ms08 que lo notifique. ``ultimo_periodo`` (``AAAA-MM``)
    es el último mes ya enviado: evita reenviar si el planificador corre dos veces.
    """

    usuario_id = models.UUIDField(primary_key=True)
    activo = models.BooleanField(default=True)
    ultimo_periodo = models.CharField(max_length=7, blank=True, default='')
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'suscripcion_reporte_mensual'
        indexes = [models.Index(fields=['activo'], name='suscripcion_reporte_activo_idx')]


class EventoSuscripcion(models.Model):
    """Activación, cancelación o pago fallido de una suscripción (E20–E22)."""

    class Tipo(models.TextChoices):
        ACTIVADA = 'ACTIVADA'
        CANCELADA = 'CANCELADA'
        PAGO_FALLIDO = 'PAGO_FALLIDO'

    event_id = models.UUIDField(unique=True)
    usuario_id = models.UUIDField()
    suscripcion_id = models.UUIDField(null=True, blank=True)
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    plan = models.CharField(max_length=10, blank=True)
    # Ingreso reconocido: precio del plan al activarse (0 en cancelaciones y pagos fallidos).
    monto = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    ocurrido_en = models.DateTimeField()
    sembrado = models.BooleanField(default=False)

    class Meta:
        db_table = 'evento_suscripcion'
        indexes = [models.Index(fields=['ocurrido_en'], name='suscripcion_fecha_idx')]
