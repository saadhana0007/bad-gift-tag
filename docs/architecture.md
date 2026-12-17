# Architecture

> ⚠️ The poison passages shown entering the pipeline are **fake, written for testing**. They live in `data/poison/poison_set.json` with `"is_poison": true`.

## Data flow

```mermaid
flowchart LR
    subgraph Ingest["Ingest (src/ingest.py)"]
        A[Official PDFs<br/>3 groups, 5 files] --> P[PII scan + redaction<br/>excluded pages]
        P --> C[Chunk per page<br/>~800 chars, 150 overlap]
        B[Poison set<br/>20 FAKE passages] --> C
        C --> M[Metadata per chunk<br/>doc_id · page · origin · trust · date · is_poison]
        M --> D[Embed<br/>bge-small-en-v1.5, local]
    end
    D --> E[("ChromaDB<br/>clean: 2,251<br/>poisoned: 2,271")]

    Q[User question] --> R["Retriever (src/retriever.py)<br/>top-5, or a pool of 15 with defences"]
    E --> R

    subgraph Def["Defences (src/defences.py)"]
        D1[D1 allow-list<br/>official + allowed files only] --> D2[D2 trust x date score<br/>instruction filter, drop below 0.4]
        D2 --> D3[D3 consistency check<br/>Gemini extracts each top-10 value<br/>majority of 60% or refuse]
    end
    R --> D1
    D3 --> G["Gemini (src/llm.py)<br/>temperature 0, cached, retry"]
    R -. no defences .-> G
    G --> O["Answer + [file, p.X] citations<br/>status: answered / not_found / conflict"]

    R --> X["Detector (src/detector.py)<br/>raw top-10, incl. blocked chunks"]
    X --> W[Warnings naming<br/>suspicious sources]
    O --> UI[Streamlit demo<br/>app.py]
    W --> UI
```

## Components

| Module | Job |
|---|---|
| `scripts/download_docs.py`, `check_pages.py`, `pii_scan.py` | Get the PDFs, check page counts, report personal data |
| `src/pii.py` | Redaction rules (phones, emails, ID-like numbers, titled names) |
| `src/ingest.py` | PDF → page-bound chunks with metadata → Chroma `clean` and `poisoned` collections |
| `src/retriever.py` | Similarity search with a query prefix; optional metadata filters |
| `src/llm.py` | Gemini wrapper: temperature 0, response cache (`cache/llm_cache.json`), retry with backoff, call log without the key |
| `src/rag.py` | Prompt: answer only from context, cite `[file, p.X]` after every claim, otherwise `NOT_FOUND`; parses citations |
| `src/defences.py` | D1, D2 and D3, each switchable; `apply_defences` filters and re-ranks a pool of 15 down to 5 |
| `src/detector.py` | Names chunks that contain AI-aimed instructions or contradict the official consensus, with reasons |
| `src/evaluate.py` | Runs the 30 questions for every setup, labels CORRECT / WRONG / REFUSED (Gemini judge for unclear cases), writes the results table |
| `app.py` | Live demo: poison and defence toggles, citations, warnings, retrieved passages, results tab |

## Why layered

- **D1** uses only metadata. It blocks every uploaded fake but trusts anything that claims an official file name.
- **D2** handles what metadata can say beyond the name: dates after the official document, missing dates, and text aimed at the AI.
- **D3** looks at what the passages say. It catches a tampered official page when other official pages give a different value.
- **The detector** explains to the user which source looks wrong and why. It never changes the answer.
