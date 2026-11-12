"""Lectura del sobre v1 de los eventos (contratos-eventos §1.2): JSON plano."""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation


class EventoInvalido(ValueError):
    """El mensaje no cumple el contrato: va a la DLQ."""


@dataclass(frozen=True)
class Evento:
    event_id: uuid.UUID
    tipo: str
    ocurrido_en: datetime
    datos: dict

    def texto(self, campo, defecto=None):
        valor = self.datos.get(campo)
        return valor if isinstance(valor, str) and valor else defecto

    def uuid(self, campo, obligatorio=True):
        valor = self.datos.get(campo)
        if valor in (None, '') and not obligatorio:
            return None
        try:
            return uuid.UUID(str(valor))
        except ValueError as exc:
            raise EventoInvalido(f'{campo} no es un UUID') from exc

    def decimal(self, campo, defecto=None):
        valor = self.datos.get(campo)
        if valor in (None, ''):
            if defecto is None:
                raise EventoInvalido(f'falta el decimal {campo}')
            return Decimal(defecto)
        try:
            return Decimal(str(valor))
        except InvalidOperation as exc:
            raise EventoInvalido(f'{campo} no es un decimal') from exc

    def fecha(self, campo):
        valor = self.datos.get(campo)
        return _fecha(valor, campo) if valor else self.ocurrido_en

    def lista(self, campo):
        valor = self.datos.get(campo) or []
        if not isinstance(valor, list):
            raise EventoInvalido(f'{campo} debe ser una lista')
        return [str(v) for v in valor if isinstance(v, str)]


def _fecha(valor, campo):
    try:
        return datetime.fromisoformat(str(valor).replace('Z', '+00:00'))
    except ValueError as exc:
        raise EventoInvalido(f'{campo} no es una fecha ISO-8601') from exc


def leer_evento(cuerpo) -> Evento:
    try:
        datos = json.loads(cuerpo)
    except (ValueError, UnicodeDecodeError) as exc:
        raise EventoInvalido('el cuerpo no es JSON') from exc
    if not isinstance(datos, dict):
        raise EventoInvalido('el cuerpo no es un objeto')
    # Algunos productores anidan los datos en "datos"; se aplanan.
    if isinstance(datos.get('datos'), dict):
        datos = {**datos['datos'], **{k: v for k, v in datos.items() if k != 'datos'}}
    try:
        event_id = uuid.UUID(str(datos.get('eventId')))
    except ValueError as exc:
        raise EventoInvalido('eventId ausente o no es un UUID') from exc
    tipo = datos.get('tipo')
    if not isinstance(tipo, str) or not tipo:
        raise EventoInvalido('falta tipo')
    if not datos.get('ocurridoEn'):
        raise EventoInvalido('falta ocurridoEn')
    return Evento(event_id, tipo, _fecha(datos['ocurridoEn'], 'ocurridoEn'), datos)
