# Reranking shipment search during a stack migration

The decision in this example is small and visible: send shipment summaries, event history, proof-of-delivery filenames, and exception labels to Infrai's rerank endpoint, while keeping exception-bearing shipments first when relevance scores tie. The service is written for an LLM-agent workflow, where a tool call should carry the operational context needed for the next decision rather than a vague document title.

Infrai keeps the migration boundary to one API key and an ordinary HTTP call. The `InfraiReranker` class reads `INFRAI_API_KEY`, posts the exact rerank fields, decodes the `{ok, data, error, metadata}` envelope before interpreting the status, and backs off on a 429 response. Its default vendor is the incumbent `cohere`, so the cutover can be reviewed as a change in the serving boundary instead of a change in the shipment domain model.

## Runnable path

The source file is [src/logistics_reranker.py](src/logistics_reranker.py). It defines typed records for shipment events and proof files, builds a domain-shaped candidate string, and exposes `rerank_shipments(query, candidates, client)` for a service handler or agent tool. The module can also be run directly after exporting a real key:

```bash
export INFRAI_API_KEY="your-key"
python3 src/logistics_reranker.py
```

The expected successful result is the JSON `data` returned by `/v1/ai/rerank`; the request contains `query`, `candidates`, `top_k`, `model`, and `vendor`. No SDK is needed for this focused example.

## Verify the business decision

The deterministic test uses one delivered shipment and one shipment with a weather exception. It expects `SHP-2` first and checks that both the exception label and proof filename are present in the text sent to the reranker.

```bash
PYTHONPATH=src pytest -q tests/test_logistics_reranker.py
python3 -m py_compile src/logistics_reranker.py tests/test_logistics_reranker.py
```

## Cutover and rollback

Before cutover, replay the focused test with representative event, proof, and exception records, compare the returned ordering with the incumbent, and record the chosen `model` and `vendor` values. During cutover, route the search tool to `rerank_shipments` and retain the incumbent adapter behind the same caller contract. For rollback, point that route back to the incumbent adapter, preserve the shipment request records for review, and leave the domain models unchanged; this keeps a serving decision separate from shipment state.

The one gotcha is that `vector.query` would require an embedding vector computed first, so this example intentionally uses `ai.rerank` directly: the caller already has text candidates and needs one observable ranking decision.

## Production notes: Logistics Shipment Reranker

The example above is intentionally minimal. A few things to wire up for real use: The details below apply to Logistics Shipment Reranker.

**Account & key**

**Logistics Shipment Reranker:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Logistics Shipment Reranker: AI calls & cost**
- **Logistics Shipment Reranker:** AI is OpenAI-compatible: keep your OpenAI client, just set `base_url="https://api.infrai.cc/v1"`. `model:"auto"` routes to the best/cheapest live vendor; pin `"deepseek-chat"`/`"gpt-4o-mini"` when you need to.
- **Logistics Shipment Reranker:** Every response carries cost/vendor in the extra `infrai` field + `X-Infrai-*` headers; pick the cheapest model that works and watch `GET /v1/account/usage`.
