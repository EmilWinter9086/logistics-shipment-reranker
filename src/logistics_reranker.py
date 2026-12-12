"""Shipment search reranking with an explicit migration boundary.

The service calls the Infrai capability named ``ai.rerank``.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class InfraiError(RuntimeError):
    """A business response returned by the API envelope."""

    def __init__(self, code: str, detail: Mapping[str, Any], status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


@dataclass(frozen=True)
class ShipmentEvent:
    kind: str
    occurred_at: str
    location: str


@dataclass(frozen=True)
class ProofOfDelivery:
    name: str
    format: str


@dataclass(frozen=True)
class ShipmentCandidate:
    shipment_id: str
    summary: str
    events: tuple[ShipmentEvent, ...] = ()
    proof: tuple[ProofOfDelivery, ...] = ()
    exceptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class RerankRequest:
    query: str
    candidates: tuple[str, ...]
    top_k: int
    model: str = "auto"
    vendor: str = "cohere"


def shipment_text(candidate: ShipmentCandidate) -> str:
    """Give the reranker the operational facts a dispatcher searches for."""
    event_text = "; ".join(
        f"{event.kind} at {event.location} on {event.occurred_at}"
        for event in candidate.events
    )
    proof_text = ", ".join(item.name for item in candidate.proof)
    exception_text = ", ".join(candidate.exceptions) or "none"
    return (
        f"Shipment {candidate.shipment_id}: {candidate.summary}. "
        f"Events: {event_text or 'none'}. Proof files: {proof_text or 'none'}. "
        f"Exceptions: {exception_text}."
    )


def prioritize_exceptions(
    candidates: Sequence[ShipmentCandidate],
) -> tuple[ShipmentCandidate, ...]:
    """Keep exception-bearing shipments first when relevance scores tie."""
    return tuple(sorted(candidates, key=lambda item: bool(item.exceptions), reverse=True))


class InfraiReranker:
    def __init__(
        self,
        api_key: str | None = None,
        opener: Callable[..., Any] = urlopen,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key or os.environ.get("INFRAI_API_KEY")
        if not self.api_key:
            raise ValueError("INFRAI_API_KEY is required")
        self.opener = opener
        self.sleep = sleep
        self.base_url = "https://api.infrai.cc"

    def _post(self, path: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        for attempt in range(3):
            request = Request(
                self.base_url + path,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with self.opener(request, timeout=20) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
            except HTTPError as error:
                status = error.code
                envelope = json.loads(error.read().decode("utf-8"))
            except URLError as error:
                if attempt == 2:
                    raise RuntimeError(f"Infrai transport failed: {error}") from error
                self.sleep(2**attempt)
                continue
            if not envelope.get("ok"):
                detail = envelope.get("error") or {"message": "request rejected"}
                raise InfraiError(str(detail.get("code", "request rejected")), detail, status)
            if status == 429:
                retry_after = response.headers.get("Retry-After", "1") if 'response' in locals() else "1"
                self.sleep(float(retry_after) if retry_after.isdigit() else 2**attempt)
                continue
            return envelope.get("data", {})
        raise RuntimeError("Infrai request retry budget exhausted")

    def rerank(self, request: RerankRequest) -> Mapping[str, Any]:
        return self._post(
            "/v1/ai/rerank",
            {
                "query": request.query,
                "candidates": list(request.candidates),
                "top_k": request.top_k,
                "model": request.model,
                "vendor": request.vendor,
            },
        )


def rerank_shipments(
    query: str, candidates: Sequence[ShipmentCandidate], client: InfraiReranker
) -> Mapping[str, Any]:
    ordered = prioritize_exceptions(candidates)
    request = RerankRequest(query, tuple(shipment_text(item) for item in ordered), min(10, len(ordered)))
    return client.rerank(request)


if __name__ == "__main__":
    sample = ShipmentCandidate(
        "SHP-1042",
        "Delivery delayed at the regional hub",
        (ShipmentEvent("delay", "2026-10-24T08:30:00Z", "Suzhou"),),
        (ProofOfDelivery("pod-SHP-1042.pdf", "pdf"),),
        ("weather delay",),
    )
    result = rerank_shipments("delayed shipments with proof of delivery", [sample], InfraiReranker())
    print(json.dumps(result, indent=2))
