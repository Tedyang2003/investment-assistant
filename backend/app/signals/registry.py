from app.signals.base import SignalSource


# Holds every known signal source, keyed by source_id. Code-first: sources are
# added via explicit register() calls at startup, not auto-discovered. Which
# sources are *enabled* and their *weight* is a separate, DB-backed concern
# (SignalSourceConfig) - this registry only answers "what sources exist".
class SignalSourceRegistry:
    def __init__(self):
        self._sources: dict[str, SignalSource] = {}

    def register(self, source: SignalSource) -> None:
        source_id = source.metadata.source_id
        if source_id in self._sources:
            raise ValueError(f"Signal source '{source_id}' is already registered")
        self._sources[source_id] = source

    def get(self, source_id: str) -> SignalSource | None:
        return self._sources.get(source_id)

    def list_all(self) -> list[SignalSource]:
        return list(self._sources.values())
