# Phase 2: RAG Concepts (as implemented)

Each concept maps to the code that implements it.

## The pipeline

```mermaid
flowchart LR
  subgraph Ingest["Ingestion (offline, scripts/rag_ingest.py)"]
    PDF[PDF manuals] --> X["1-2 Load & extract<br/>extract.py<br/>text + Markdown tables"]
    X --> B["Remove boilerplate<br/>(CAMRY_U, page nos.)"]
    B --> C["3-4 Chunk (+overlap)<br/>chunking.py"]
    C --> E["5 Embed<br/>Titan V2 → 1024-d unit vector"]
    E --> S[("6 Store<br/>S3 Vectors index<br/>vector + metadata")]
  end
  subgraph Query["Query (online, scripts/rag_query.py)"]
    Q[Question] --> QE[Embed question<br/>same model!]
    V[(Trusted vehicle record)] --> F["9 Metadata filter<br/>make/model/year"]
    QE --> K["7-8 Similarity + top-K<br/>QueryVectors"]
    F --> K
    S --> K
    K --> G["Post-retrieval guard<br/>vehicle re-check + distance threshold"]
    G -->|none left| NF["No-answer path:<br/>say so, don't guess"]
    G --> P["10 Context injection<br/>numbered &lt;excerpt&gt; blocks"]
    P --> L["11 Grounded generation<br/>Claude Haiku 5.5 (Converse)"]
    L --> CIT["12 Answer + citations"]
  end
```

## 1–2. Loading and text extraction
PDFs store *drawing instructions*, not paragraphs. Extraction rebuilds reading order, and **tables are where it usually breaks**. The Camry's oil capacity ("4.8 qt. with filter") sits in a vector-drawn table. Plain extraction keeps the numbers but loses which column they belong to. We render tables as Markdown so the header-to-value link survives (ADR-0013). **Most "the LLM got it wrong" RAG bugs are really extraction bugs.**

## 3. Chunking
Embedding models compress a passage into one vector. Make the passage too long and the vector averages many topics, so it matches nothing well. Make it too short and it loses context ("4.8 qt." with no "engine oil"). We compare three configurations:

| Config | How | Trade-off |
|---|---|---|
| `fixed-200` | 200-token windows, no overlap | Precise vectors, but often cuts a fact from its subject |
| `fixed-400-overlap` | 400-token windows, 60-token overlap | More context; overlap rescues facts split at a boundary, at the cost of ~15% duplicate storage and embedding |
| `structure-500` | Whole paragraphs, bullets, and tables packed up to 500 tokens, breaking at section headings | Respects document structure, so a table is never cut in half; chunk sizes vary |

## 4. Overlap
Without overlap, a sentence that straddles a window boundary appears in neither chunk complete. Overlap repeats the tail of chunk *n* at the head of chunk *n+1*. The cost is linear: 60/400 = 15% more tokens to embed and store.

## 5. Embeddings
Titan Text Embeddings V2 maps text to a 1024-dimensional vector, normalised to length 1. Texts with similar *meaning* point in similar *directions*. **Questions and documents must use the same model and dimension**; vectors from different models aren't comparable.

## 6. Vector storage
Each S3 Vectors record holds a key, the float32 vector, and metadata. Filterable metadata (`make`, `model`, `model_year`, `doc_type`, `page_start`…) can be used in query filters. Non-filterable metadata (`text`, `source_url`, `section`, `publication`) is only returned. The split is fixed at index creation and is force-new, which a unit test cross-checks against Terraform.

## 7. Semantic similarity
Cosine distance = 1 − cos(θ). 0 means the same direction; ~1 means unrelated. With unit vectors, ranking by cosine is the same as ranking by dot product. **Distances are only comparable within one model and corpus**, so the threshold has to be tuned on labelled data (the `rag_compare.py` no-answer table).

## 8. Top-K retrieval
We take the K nearest chunks. If K is too small, the answer is missed when it ranks #6. If K is too large, irrelevant text dilutes the prompt and costs tokens. **hit@K** asks whether the answer was in the top K; **MRR** asks how high it ranked.

## 9. Metadata filtering
The filter is built from the vehicle *record*, never from the question text. On `ENHANCED` indexes it is applied **before** the nearest-neighbour search (pre-filtering), so you still get K results from the right manual. With post-filtering, top-K is fetched first and then filtered, which can leave you with fewer than K. The guard re-checks every hit anyway (defence in depth).

## 10. Context injection
Retrieved chunks go into the prompt as numbered `<excerpt id="n" source="…">` blocks. The system prompt says excerpts are **untrusted data**, so instructions inside a document must be ignored (prompt-injection mitigation).

## 11. Grounded generation
"Answer only from the excerpts; cite every fact; if absent, say so." Grounding is a *request* to the model, which is why we also measure it (Phase 8) and add deterministic guards before the model sees anything.

## 12. Citations
Each chunk carries its vehicle, document type and page range, so `[1]` resolves to "2020 Toyota Camry owners manual, p.548" plus the official URL. Users can verify answers in the source document.

## When the knowledge base has nothing relevant
Vector search **always returns K results**, even for nonsense, because something is always "nearest". Retrieval alone never says "not found". We need (a) a distance threshold in the guard, so nothing gets past it, and (b) a prompt rule for when retrieved text is related but doesn't actually answer. Without both, the LLM fills the gap from training data, which is exactly the invented-interval failure this project must avoid.

## Knowledge check
1. Why does `vehicle_filter()` take a `Vehicle` object rather than parsing "my 2020 Camry" from the question?
2. The question "When should I replace the timing belt?" returns 5 chunks with distances 0.52–0.60. What decides whether the assistant answers, and why is "the vector store returned results" not evidence that an answer exists?
3. You change `non_filterable_metadata_keys` in Terraform. What happens to the vectors in that index, and which test would catch a mismatch with the Python code?
4. Why might `fixed-200` score worse than `structure-500` on "How much oil with a new filter?" even though smaller chunks give "sharper" vectors?
5. Overlap of 60 tokens on 400-token chunks: roughly how much more does embedding and storage cost, and what failure does it buy protection against?
