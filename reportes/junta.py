"""Dashboard ejecutivo de la junta (HU-55 · RF-21 · CU-09 · escenario 9).

Por cada uno de los últimos N trimestres (el actual incluido): usuarios registrados,
nuevos y activos; transacciones y volumen; ingresos por fuente (comisiones de usuarios que
operan solos, comisiones de operaciones con comisionista y suscripciones) y por mercado;
usuarios, transacciones y volumen por mercado y por sector; tipos de usuario (premium,
básico, por rol, por nivel bursátil y con comisionista) con sus transacciones por mercado;
intereses de mercado y sector, de todos y de los nuevos del trimestre; y la variación frente
al trimestre anterior.

**Usuario activo** en un trimestre: tuvo al menos una ejecución o un depósito/retiro en él.
**Con comisionista** en un trimestre: alguna de sus ejecuciones la firmó un comisionista
(``comisionista_id`` de E12/E13). El nivel bursátil llega en E02 desde el 18-nov; los
usuarios sin él cuentan como ``SIN_DATO``.
Los datos sembrados (``sembrar_junta``) se incluyen por defecto y la respuesta lo dice.
"""

import csv
import io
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
NIVELES = ('PRINCIPIANTE', 'INTERMEDIO', 'AVANZADO')
SIN_DATO = 'SIN_DATO'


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


def _desglose(ejecuciones, sectores, niveles):
    """Usuarios, transacciones y volumen por mercado y sector, quién operó con comisionista y
    transacciones por mercado de cada grupo (nivel bursátil y con/sin comisionista)."""
    por_mercado = defaultdict(lambda: {'transacciones': 0, 'volumen': CERO, 'comisiones': CERO,
                                       'usuarios': set()})
    por_sector = defaultdict(lambda: {'transacciones': 0, 'volumen': CERO, 'usuarios': set()})
    con_comisionista = set()
    por_grupo = defaultdict(Counter)
    for fila in ejecuciones.values('mercado', 'ticker', 'usuario_id', 'comisionista_id').annotate(
            n=Count('id'), v=Sum(F('cantidad') * F('precio'))):
        mercado = por_mercado[fila['mercado']]
        mercado['transacciones'] += fila['n']
        mercado['volumen'] += fila['v'] or CERO
        mercado['usuarios'].add(fila['usuario_id'])
        sector = por_sector[sectores.get(fila['ticker'], SIN_SECTOR)]
        sector['transacciones'] += fila['n']
        sector['volumen'] += fila['v'] or CERO
        sector['usuarios'].add(fila['usuario_id'])
        if fila['comisionista_id']:
            con_comisionista.add(fila['usuario_id'])
        nivel = niveles.get(fila['usuario_id']) or SIN_DATO
        por_grupo[nivel][fila['mercado']] += fila['n']
        asesoria = 'CON_COMISIONISTA' if fila['comisionista_id'] else 'SIN_COMISIONISTA'
        por_grupo[asesoria][fila['mercado']] += fila['n']
    return por_mercado, por_sector, con_comisionista, por_grupo


def _intereses(filas, tipo):
    return [{'codigo': i['codigo'], 'usuarios': i['n']} for i in filas if i['tipo'] == tipo]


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
    niveles = dict(usuarios.values_list('usuario_id', 'nivel_experiencia'))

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
        con_asesoria = com_trimestre.filter(comisionista_id__isnull=False).aggregate(
            plataforma=Sum('parte_plataforma'), comisionistas=Sum('parte_comisionista'))
        ingreso_con_comisionista = con_asesoria['plataforma'] or CERO
        ingreso_suscripciones = suscripciones.filter(
            tipo=EventoSuscripcion.Tipo.ACTIVADA, ocurrido_en__gte=inicio, ocurrido_en__lt=fin,
        ).aggregate(s=Sum('monto'))['s'] or CERO

        por_mercado, por_sector, con_comisionista, por_grupo = _desglose(del_trimestre, sectores, niveles)
        for orden, parte in com_trimestre.values_list('orden_id', 'parte_plataforma'):
            por_mercado[mercado_de_orden.get(orden, 'SIN_MERCADO')]['comisiones'] += parte

        registrados = usuarios.filter(registrado_en__lt=fin)
        corte = min(fin, ahora)
        premium = registrados.filter(premium_hasta__gte=corte).count()
        total_registrados = registrados.count()
        roles = Counter(UsuarioRol.objects.filter(usuario__in=registrados).values_list('rol', flat=True))
        intereses = (InteresUsuario.objects.filter(desde__lt=fin, usuario_id__in=registrados.values('usuario_id'))
                     .values('tipo', 'codigo').annotate(n=Count('usuario_id')).order_by('-n', 'codigo'))

        nuevos = usuarios.filter(registrado_en__gte=inicio, registrado_en__lt=fin)
        intereses_nuevos = (InteresUsuario.objects.filter(usuario_id__in=nuevos.values('usuario_id'))
                            .values('tipo', 'codigo').annotate(n=Count('usuario_id')).order_by('-n', 'codigo'))
        por_nivel = Counter(n or SIN_DATO for n in registrados.values_list('nivel_experiencia', flat=True))
        con_comisionista &= ids_validos

        volumen = totales['volumen'] or CERO
        fila = {
            'trimestre': etiqueta,
            'desde': inicio.date().isoformat(),
            'hasta': (fin - timedelta(days=1)).date().isoformat(),
            'usuariosRegistrados': total_registrados,
            'usuariosNuevos': nuevos.count(),
            'usuariosActivos': len(activos),
            'transacciones': totales['n'],
            'volumen': _dinero(volumen),
            'ingresos': {
                'comisiones': _dinero(ingreso_comisiones), 'suscripciones': _dinero(ingreso_suscripciones),
                'total': _dinero(ingreso_comisiones + ingreso_suscripciones),
                # Ingresos por fuente (escenario 9): usuarios que operan solos frente a operaciones con
                # comisionista; `pagadoComisionistas` es la parte del comisionista (no es ingreso de la
                # plataforma) y se informa para que la junta vea el reparto completo.
                'porFuente': {
                    'usuarios': _dinero(ingreso_comisiones - ingreso_con_comisionista),
                    'conComisionista': _dinero(ingreso_con_comisionista),
                    'suscripciones': _dinero(ingreso_suscripciones),
                    'pagadoComisionistas': _dinero(con_asesoria['comisionistas']),
                },
            },
            'porMercado': sorted(({'mercado': m, 'transacciones': d['transacciones'], 'volumen': _dinero(d['volumen']),
                                   'comisiones': _dinero(d['comisiones']), 'usuarios': len(d['usuarios'])}
                                  for m, d in por_mercado.items()), key=lambda x: -Decimal(x['volumen'])),
            'porSector': sorted(({'sector': s, 'transacciones': d['transacciones'], 'volumen': _dinero(d['volumen']),
                                  'usuarios': len(d['usuarios'])} for s, d in por_sector.items()),
                                key=lambda x: -Decimal(x['volumen'])),
            'tiposUsuario': {
                'premium': premium, 'basico': total_registrados - premium, 'porRol': dict(roles),
                'porNivel': {n: por_nivel.get(n, 0) for n in (*NIVELES, SIN_DATO)},
                'conComisionista': len(con_comisionista),
                # Transacciones del trimestre por mercado de cada grupo (nivel y con/sin comisionista).
                'transaccionesPorGrupo': [
                    {'grupo': g, 'mercado': m, 'transacciones': n}
                    for g in (*NIVELES, SIN_DATO, 'CON_COMISIONISTA', 'SIN_COMISIONISTA')
                    for m, n in sorted(por_grupo[g].items())
                ],
            },
            'intereses': {'mercados': _intereses(intereses, 'MERCADO'), 'sectores': _intereses(intereses, 'SECTOR')},
            # Crecimiento de usuarios nuevos por interés: intereses de los registrados en el trimestre.
            'nuevosPorInteres': {'mercados': _intereses(intereses_nuevos, 'MERCADO'),
                                 'sectores': _intereses(intereses_nuevos, 'SECTOR')},
            'variacionVolumenPct': _variacion(volumen, volumen_anterior),
            'variacionActivosPct': _variacion(len(activos), activos_anterior),
        }
        volumen_anterior, activos_anterior = volumen, len(activos)
        filas.append(fila)

    ultimo = EventoProcesado.objects.aggregate(m=Max('ocurrido_en'))['m']
    sembrados = incluir_sembrados and Usuario.objects.filter(sembrado=True).exists()
    return {'datosHasta': ultimo.isoformat() if ultimo else None, 'incluyeSembrados': sembrados,
            'trimestres': filas}


def a_csv(datos):
    """Exportación del dashboard (UI-JUN-02) en CSV para Excel: UTF-8 con BOM, ``;`` y coma decimal."""
    salida = io.StringIO()
    salida.write('\ufeff')
    w = csv.writer(salida, delimiter=';', lineterminator='\r\n')

    def num(valor):
        return str(valor).replace('.', ',')

    w.writerow(['Dashboard de la junta directiva · Acciones UD'])
    w.writerow(['Datos actualizados hasta', datos['datosHasta'] or 'sin eventos procesados'])
    if datos['incluyeSembrados']:
        w.writerow(['Incluye datos de demostración'])
    w.writerow([])
    filas = datos['trimestres']
    w.writerow(['Indicador', *[t['trimestre'] for t in filas]])
    for titulo, valor in (
        ('Usuarios registrados', lambda t: t['usuariosRegistrados']),
        ('Usuarios nuevos', lambda t: t['usuariosNuevos']),
        ('Usuarios activos', lambda t: t['usuariosActivos']),
        ('Transacciones', lambda t: t['transacciones']),
        ('Volumen operado (USD)', lambda t: num(t['volumen'])),
        ('Ingresos totales (USD)', lambda t: num(t['ingresos']['total'])),
        ('Comisiones de usuarios sin comisionista (USD)', lambda t: num(t['ingresos']['porFuente']['usuarios'])),
        ('Comisiones de operaciones con comisionista (USD)',
         lambda t: num(t['ingresos']['porFuente']['conComisionista'])),
        ('Suscripciones (USD)', lambda t: num(t['ingresos']['suscripciones'])),
        ('Pagado a comisionistas (USD)', lambda t: num(t['ingresos']['porFuente']['pagadoComisionistas'])),
        ('Usuarios premium', lambda t: t['tiposUsuario']['premium']),
        ('Usuarios básicos', lambda t: t['tiposUsuario']['basico']),
        ('Usuarios con comisionista', lambda t: t['tiposUsuario']['conComisionista']),
        *[(f'Nivel {n.lower()}', lambda t, n=n: t['tiposUsuario']['porNivel'][n]) for n in (*NIVELES, SIN_DATO)],
    ):
        w.writerow([titulo, *[valor(t) for t in filas]])
    for t in filas:
        w.writerow([])
        w.writerow([f"{t['trimestre']} ({t['desde']} a {t['hasta']})"])
        w.writerow(['Mercado', 'Usuarios', 'Transacciones', 'Volumen (USD)', 'Comisiones (USD)'])
        for m in t['porMercado']:
            w.writerow([m['mercado'], m['usuarios'], m['transacciones'], num(m['volumen']), num(m['comisiones'])])
        w.writerow(['Sector', 'Usuarios', 'Transacciones', 'Volumen (USD)'])
        for s in t['porSector']:
            w.writerow([s['sector'], s['usuarios'], s['transacciones'], num(s['volumen'])])
        w.writerow(['Grupo', 'Mercado', 'Transacciones'])
        for g in t['tiposUsuario']['transaccionesPorGrupo']:
            w.writerow([g['grupo'], g['mercado'], g['transacciones']])
        w.writerow(['Interés', 'Código', 'Usuarios', 'Nuevos del trimestre'])
        nuevos = {(k, i['codigo']): i['usuarios'] for k in ('mercados', 'sectores')
                  for i in t['nuevosPorInteres'][k]}
        for k, nombre in (('mercados', 'Mercado'), ('sectores', 'Sector')):
            for i in t['intereses'][k]:
                w.writerow([nombre, i['codigo'], i['usuarios'], nuevos.get((k, i['codigo']), 0)])
    return salida.getvalue()
