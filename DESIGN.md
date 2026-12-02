# Local GraphRAG Design

Target: one local user on Windows with 8 GB RAM. Approval pending.

Stack: React/TypeScript/Vite, Cytoscape.js, PDF.js; Python/FastAPI,
Pydantic, SQLite/FTS5, NumPy, NetworkX, igraph/leidenalg.
Local Ollama runs Qwen2.5-3B-Instruct Q4_K_M sequentially.
Embedding: multilingual-e5-small, tokenizer-aware child chunks.
PDF: PyMuPDF; DOCX: python-docx; DOC: optional LibreOffice;
scans: optional Vietnamese Tesseract.

Each validated project ID has a separate SQLite database, documents,
vectors, cache, logs and chat. SQLite stores nodes, directed edges,
evidence, sources, jobs, communities, reports and citations. Versioned
NumPy vectors map rows to database IDs. Publish consistent generations.
Bind to loopback and validate paths. Never share conversation context.

Indexing preserves source pages/paragraphs, extracts schema-validated
entities and relationships, verifies evidence quotes, merges aliases
conservatively, embeds chunks and generates source-linked reports.
Persist checkpoints and support resume/cancel. Do not auto-index the
entire textbook or fabricate results when the model is unavailable.

Local: entity/text matching -> bounded BFS -> rank evidence -> answer.
BFS only expands graph search, initially depth 2 with visited tracking,
node/edge budgets and preserved relation direction. Include supported
cross-edges beyond the BFS tree. Global uses hierarchical community
reports and sequential intermediate aggregation. Citation IDs link claims
to source excerpts and supported graph IDs. Citation subgraphs show
supporting evidence, not all retrieved candidates. Abstain when needed.
Schema validation alone does not guarantee semantic correctness.

UI: chat first; upload/job progress; graph search/filter/expansion;
source PDF and citation subgraph; history; runtime health and errors.
Initial Qwen context: 8192 tokens including output. Single generation,
small OCR/embedding batches, bounded graph display, chat priority.

Alternative: Neo4j/vector services deferred until justified by scale.
Microsoft GraphRAG is a reference; custom orchestration implements BFS
and resource limits. Deliver storage, ingestion/graph, local chat,
global search, then evaluation. Test project isolation, BFS, restart,
source integrity, invalid outputs and desktop/mobile browser workflows.
Measure extraction/retrieval/answer accuracy, citation support, RAM and
latency before making performance claims.

Observed: textbook/images present; no app or Git repository. Python and
Node present; Ollama not found on PATH. Preserve the empty docs file.
Lock compatible dependency versions during installation.
