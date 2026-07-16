from app.signals.personas.contrarian import ContrarianPersona
from app.signals.personas.growth import GrowthPersona
from app.signals.personas.momentum import MomentumPersona
from app.signals.personas.value import ValuePersona
from app.signals.registry import SignalSourceRegistry


def register_personas(registry: SignalSourceRegistry) -> None:
    registry.register(ValuePersona())
    registry.register(GrowthPersona())
    registry.register(MomentumPersona())
    registry.register(ContrarianPersona())
