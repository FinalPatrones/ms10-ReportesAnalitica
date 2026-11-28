from django.db import migrations, models


class Migration(migrations.Migration):
    """Suscripción al reporte mensual automático (HU-57 · RF-30 · CU-18)."""

    dependencies = [
        ('reportes', '0002_usuario_nivel_experiencia'),
    ]

    operations = [
        migrations.CreateModel(
            name='SuscripcionReporteMensual',
            fields=[
                ('usuario_id', models.UUIDField(primary_key=True, serialize=False)),
                ('activo', models.BooleanField(default=True)),
                ('ultimo_periodo', models.CharField(blank=True, default='', max_length=7)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'suscripcion_reporte_mensual',
                'indexes': [models.Index(fields=['activo'], name='suscripcion_reporte_activo_idx')],
            },
        ),
    ]
