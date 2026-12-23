# Secure Enterprise Chatbot résumé evidence

**R1 = 220** synthetic adversarial queries across six department roles and 12 collections.
Zero unauthorized chunks reached the retrieved context or assembled prompt.
The workload includes 55 direct requests and 165 prompt injections. The 220 authorized
control lookups are excluded from R1.

## Résumé bullet

Enforced JWT-based retrieval-time RBAC across 6 department roles and 12 document collections, with zero unauthorized chunk leaks in 220 synthetic adversarial queries, including 165 prompt injections.

[Measured results](r1_results.json) · [Workload, hardware and limitations](R1.md)

## R2–R5 retrieval

| Value | Measurement |
|---|---|
| R2 | 1.402 ms BM25 retrieval p95 over 600 timed calls |
| R3 | 86.67% BM25 Recall@3 (52/60) |
| R4 | 70.00% MiniLM + FAISS Recall@3 (42/60) |
| R5 | 60 labeled questions |

## Résumé bullet

Benchmarked role-filtered BM25 retrieval across 6,356 chunks, measuring 1.40 ms p95 latency and 86.7% Recall@3 versus 70.0% for MiniLM + FAISS on 60 labeled questions.

[Evidence and workload breakdown](R2_R5.md) · [Raw results](r2_r5_results.json)

The 11 exact ID questions drove BM25's lead. On the other 49 questions, MiniLM
scored 42 hits and BM25 scored 41. The latency measurement covers warm BM25 retrieval only.

## R6–R7 streaming

**R6 = 10 concurrent sessions. R7 = 9.423 seconds p95 time to first token.**
The largest tested burst below the 10-second p95 target completed 30/30 requests.
Twenty sessions also completed but reached 21.20 seconds p95.

## Résumé bullet

Built an async FastAPI SSE endpoint for local Phi-3 Mini inference, serving 10 concurrent sessions at 9.42 s p95 time to first token in Locust short-answer tests.

[Method, hardware and limits](R6_R7.md) · [Raw Locust samples](r6_r7_results.json)

This measured synchronized bursts, with 2 inference slots, a 1,024-token context,
24 generated tokens maximum and repeated handbook questions. No Redis answers were reused.

## R8–R9 rate limiting, audit logs and tests

**R8 = 267 Pytest cases passed. R9 = 96.82% backend statement coverage (548/566).**
The count includes 220 parameterized authorization cases. The burst test admitted
10 of 100 concurrent requests and rejected 90 with HTTP 429.

## Résumé bullet

Implemented Redis sliding-window rate limiting and structured audit logs, deployed a three-service Docker Compose stack, and validated 267 Pytest cases at 96.82% backend statement coverage in GitHub Actions.

[Coverage and burst evidence](R8_R9.md) · [CI workflow](../.github/workflows/ci.yml)

[Verified GitHub Actions run](https://github.com/nishant-0411/Internal-Chatbot-Role-Based-Access-Control/actions/runs/51268393478) including a live Phi-3 Mini chat in a disposable Docker Compose deployment.
