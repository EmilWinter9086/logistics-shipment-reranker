from logistics_reranker import (
    ProofOfDelivery,
    ShipmentCandidate,
    ShipmentEvent,
    prioritize_exceptions,
    shipment_text,
)


def test_exception_shipment_is_first_and_operational_facts_are_searchable():
    clear = ShipmentCandidate("SHP-1", "Delivered", proof=(ProofOfDelivery("pod.pdf", "pdf"),))
    delayed = ShipmentCandidate(
        "SHP-2",
        "Delivery delayed",
        events=(ShipmentEvent("delay", "2026-10-24", "Suzhou"),),
        exceptions=("weather delay",),
    )

    ordered = prioritize_exceptions([clear, delayed])

    assert ordered[0].shipment_id == "SHP-2"
    assert "weather delay" in shipment_text(ordered[0])
    assert "pod.pdf" in shipment_text(clear)
