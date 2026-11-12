"""Dashboard ejecutivo de la junta (HU-55 · RF-21 · CU-09 · escenario 9).

Por cada uno de los últimos N trimestres (el actual incluido): usuarios registrados,
nuevos y activos; transacciones y volumen; ingresos por fuente (comisiones de la
plataforma y suscripciones) y por mercado; volumen por sector; tipos de usuario (premium,
básico y por rol); intereses de mercado y sector; y la variación frente al trimestre
anterior.

**Usuario activo** en un trimestre: tuvo al menos una ejecución o un depósito/retiro en él.
Los datos sembrados (``sembrar_junta``) se incluyen por defecto y la respuesta lo dice.
"""

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from django.db.models import Count, F, Max, Q, Sum

from .catalogo import SIN_SECTOR
from .models import (
    Accion,
    Comision,
    Ejecucion,
    EventoProcesado,
    EventoSuscripcion,
    InteresUsuario,
    MovimientoSaldo,
    Usuario,
    UsuarioRol,
)
from .usuario import MOVIMIENTOS_DINERO

CERO = Decimal('0')
TRIMESTRES_MAXIMOS = 8


def _dinero(valor):
    return format(Decimal(valor or 0).quantize(Decimal('0.01')), 'f')


def trimestres(n, ahora=None):
    """Los últimos ``n`` trimestres como ``(etiqueta, inicio, fin)``, del más viejo al actual."""
    ahora = ahora or datetime.now(UTC)
    anio, trimestre = ahora.year, (ahora.month - 1) // 3 + 1
    lista = []
    for _ in range(n):
        inicio = datetime(anio, 3 * (trimestre - 1) + 1, 1, tzinfo=UTC)
        fin = datetime(anio + 1, 1, 1, tzinfo=UTC) if trimestre == 4 else datetime(anio, 3 * trimestre + 1, 1,
                                                                                   tzinfo=UTC)
        lista.append((f'{anio}-T{trimestre}', inicio, fin))
        anio, trimestre = (anio - 1, 4) if trimestre == 1 else (anio, trimestre - 1)
    return list(reversed(lista))


def _variacion(actual, anterior):
    if anterior in (None, 0, CERO):
        return None
    return round(float((Decimal(actual) - Decimal(anterior)) / Decimal(anterior) * 100), 1)


def dashboard(n=3, incluir_sembrados=True, ahora=None):
    ahora = ahora or datetime.now(UTC)
    filtro = Q() if incluir_sembrados else Q(sembrado=False)
    usuarios = Usuario.objects.filter(filtro)
    ejecuciones = Ejecucion.objects.filter(filtro)
    comisiones = Comision.objects.filter(filtro)
    suscripciones = EventoSuscripcion.objects.filter(filtro)
    sectores = dict(Accion.objects.values_list('ticker', 'sector'))
    mercado_de_orden = dict(ejecuciones.values_list('orden_id', 'mercado'))
    ids_validos = set(usuarios.values_list('usuario_id', flat=True))

    filas = []
    volumen_anterior = activos_anterior = None
    for etiqueta, inicio, fin in trimestres(n, ahora):
        en_periodo = {'ejecutada_en__gte': inicio, 'ejecutada_en__lt': fin}
        del_trimestre = ejecuciones.filter(**en_periodo)
        totales = del_trimestre.aggregate(n=Count('id'), volumen=Sum(F('cantidad') * F('precio')))

        activos = set(del_trimestre.values_list('usuario_id', flat=True))
        activos |= set(MovimientoSaldo.objects.filter(tipo__in=MOVIMIENTOS_DINERO, ocurrido_en__gte=inicio,
                                                      ocurrido_en__lt=fin).values_list('usuario_id', flat=True))
        activos &= ids_validos

        com_trimestre = comisiones.filter(ocurrido_en__gte=inicio, ocurrido_en__lt=fin)
        ingreso_comisiones = com_trimestre.aggregate(s=Sum('parte_plataforma'))['s'] or CERO
        ingreso_suscripciones = suscripciones.filter(
            tipo=EventoSuscripcion.Tipo.ACTIVADA, ocurrido_en__gte=inicio, ocurrido_en__lt=fin,
        ).aggregate(s=Sum('monto'))['s'] or CERO

        por_mercado = defaultdict(lambda: {'transacciones': 0, 'volumen': CERO, 'comisiones': CERO})
        por_sector = defaultdict(lambda: {'transacciones': 0, 'volumen': CERO})
        for fila in del_trimestre.values('mercado', 'ticker').annotate(n=Count('id'),
                                                                       v=Sum(F('cantidad') * F('precio'))):
            por_mercado[fila['mercado']]['transacciones'] += fila['n']
            por_mercado[fila['mercado']]['volumen'] += fila['v'] or CERO
            sector = por_sector[sectores.get(fila['ticker'], SIN_SECTOR)]
            sector['transacciones'] += fila['n']
            sector['volumen'] += fila['v'] or CERO
        for orden, parte in com_trimestre.values_list('orden_id', 'parte_plataforma'):
            por_mercado[mercado_de_orden.get(orden, 'SIN_MERCADO')]['comisiones'] += parte

        registrados = usuarios.filter(registrado_en__lt=fin)
        corte = min(fin, ahora)
        premium = registrados.filter(premium_hasta__gte=corte).count()
        total_registrados = registrados.count()
        roles = Counter(UsuarioRol.objects.filter(usuario__in=registrados).values_list('rol', flat=True))
        intereses = (InteresUsuario.objects.filter(desde__lt=fin, usuario_id__in=registrados.values('usuario_id'))
                     .values('tipo', 'codigo').annotate(n=Count('usuario_id')).order_by('-n', 'codigo'))

        volumen = totales['volumen'] or CERO
        fila = {
            'trimestre': etiqueta,
            'desde': inicio.date().isoformat(),
            'hasta': (fin - timedelta(days=1)).date().isoformat(),
            'usuariosRegistrados': total_registrados,
            'usuariosNuevos': usuarios.filter(registrado_en__gte=inicio, registrado_en__lt=fin).count(),
            'usuariosActivos': len(activos),
            'transacciones': totales['n'],
            'volumen': _dinero(volumen),
            'ingresos': {'comisiones': _dinero(ingreso_comisiones), 'suscripciones': _dinero(ingreso_suscripciones),
                         'total': _dinero(ingreso_comisiones + ingreso_suscripciones)},
            'porMercado': sorted(({'mercado': m, 'transacciones': d['transacciones'], 'volumen': _dinero(d['volumen']),
                                   'comisiones': _dinero(d['comisiones'])} for m, d in por_mercado.items()),
                                 key=lambda x: -Decimal(x['volumen'])),
            'porSector': sorted(({'sector': s, 'transacciones': d['transacciones'], 'volumen': _dinero(d['volumen'])}
                                 for s, d in por_sector.items()), key=lambda x: -Decimal(x['volumen'])),
            'tiposUsuario': {'premium': premium, 'basico': total_registrados - premium, 'porRol': dict(roles)},
            'intereses': {
                'mercados': [{'codigo': i['codigo'], 'usuarios': i['n']} for i in intereses if i['tipo'] == 'MERCADO'],
                'sectores': [{'codigo': i['codigo'], 'usuarios': i['n']} for i in intereses if i['tipo'] == 'SECTOR'],
            },
            'variacionVolumenPct': _variacion(volumen, volumen_anterior),
            'variacionActivosPct': _variacion(len(activos), activos_anterior),
        }
        volumen_anterior, activos_anterior = volumen, len(activos)
        filas.append(fila)

    ultimo = EventoProcesado.objects.aggregate(m=Max('ocurrido_en'))['m']
    sembrados = incluir_sembrados and Usuario.objects.filter(sembrado=True).exists()
    return {'datosHasta': ultimo.isoformat() if ultimo else None, 'incluyeSembrados': sembrados,
            'trimestres': filas}
