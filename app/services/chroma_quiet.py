"""The vector store's telemetry, replaced by a client that does nothing.

chromadb ships a product-telemetry client (PostHog) that fires on every client start and collection open. Switching it
off with ANONYMIZED_TELEMETRY=False and Settings(anonymized_telemetry=False) is not enough: with chromadb 0.5.23 and
posthog 7.x the sender is still called (reproduced 2026-11-13; the journal's "Failed to send telemetry event" lines are
those calls failing on a signature mismatch). Nothing is sent today only because of that mismatch. The offline promise must
not rest on a version accident, so every client the project opens uses these settings: the telemetry implementation is a
class whose capture() returns at once.

Imports only chromadb's light base class (no model, no index), so scripts can use it freely."""
from __future__ import annotations

from chromadb.config import Settings
from chromadb.telemetry.product import ProductTelemetryClient, ProductTelemetryEvent
from overrides import override  # chromadb's own dependency; its base class enforces the decorator

_IMPL = "app.services.chroma_quiet.NoProductTelemetry"


class NoProductTelemetry(ProductTelemetryClient):
    @override
    def capture(self, event: ProductTelemetryEvent) -> None:    # noqa: D102  (nothing leaves the device)
        return None


def settings() -> Settings:
    return Settings(anonymized_telemetry=False, chroma_product_telemetry_impl=_IMPL, chroma_telemetry_impl=_IMPL)
