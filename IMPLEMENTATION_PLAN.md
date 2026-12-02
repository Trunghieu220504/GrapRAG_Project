# GraphRAG Implementation Plan

Spec: DESIGN.md. Execute inline; no delegation. Python 3.12 is available;
use it instead of 3.11 after dependency verification. Preserve existing files.

- [ ] Storage/retrieval: backend/store.py, graph.py, tests/test_core.py.
  Tests first: project traversal, cross-project isolation, BFS depth/cycles,
  cross-edges, evidence validation and citation IDs.
- [ ] Ingestion/runtime: backend/documents.py, llm.py, pipeline.py, vectors.py.
  Verify resumable jobs, parsing failures, model-offline behavior, E5 token
  limits, vector generation mapping and grounded extraction.
- [ ] API: backend/main.py and integration tests. Verify uploads, jobs,
  scoped conversations, graph/evidence endpoints, errors and SSE progress.
- [ ] Frontend: React chat, documents, graph, citation panel and settings.
  Verify empty/offline states, upload flow, graph selection and history.
- [ ] Communities/global: persisted recursive Leiden hierarchy and reports;
  sequential evidence-linked aggregation, with missing-evidence abstention.
- [ ] Verification/delivery: pytest, frontend build, browser desktop/mobile,
  Ollama health, real-source parsing, launch script and README.

Review focus: malformed source files; LLM schema versus semantic errors;
cancel/resume without duplicate graph facts; source IDs across projects;
stale citation versions after reindexing. No fabricated demo graph/answers.
