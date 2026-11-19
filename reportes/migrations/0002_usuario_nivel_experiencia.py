from django.db import migrations, models


class Migration(migrations.Migration):
    """Nivel bursátil del usuario (E02 PreferenciasActualizadas) para el dashboard de la junta."""

    dependencies = [('reportes', '0001_modelos_lectura')]

    operations = [
        migrations.AddField(
            model_name='usuario',
            name='nivel_experiencia',
            field=models.CharField(blank=True, default='', max_length=15),
        ),
    ]
