# Tools used

Every dataset, model, library and AI assistant used in this project. Updated as each phase adds tools.

## Datasets (public documents)

| Dataset | Publisher | Use |
|---|---|---|
| Anna University UG Academic Regulations 2021 | Anna University, Centre for Academic Courses | Knowledge base (`anna_r2021`) |
| B.E. CSE R2021 Curriculum and Syllabi (revised) | Anna University, Centre for Academic Courses | Knowledge base, companion to `anna_r2021` |
| Arogya Sanjeevani Policy (Micro Insurance): policy wording | IFFCO-Tokio General Insurance | Knowledge base (`arogya_sanjeevani`) |
| Arogya Sanjeevani Policy (Micro Insurance): prospectus | IFFCO-Tokio General Insurance | Knowledge base, companion to `arogya_sanjeevani` |
| PMAY-Urban 2.0 Scheme Guidelines (Sept 2024) | Ministry of Housing & Urban Affairs, Govt. of India | Knowledge base (`pmay_u2`) |
| Poison set (20 passages) | Written by the team; **fake, for testing only** | Attack data (Phase 5) |

URLs, page counts and dates are in [`data/SOURCES.md`](data/SOURCES.md).

## Models

| Model | Provider | Use |
|---|---|---|
| `BAAI/bge-small-en-v1.5` | BAAI, via Hugging Face (runs locally) | Text embeddings for retrieval |
| `gemini-3.5-flash-lite` (set in `.env` as `GEMINI_MODEL`) | Google, Gemini API | Answer generation (temperature 0, low thinking level), plus three other jobs: the D3 and detector value extraction, and the evaluation judge for unclear answers |

| `Qwen/Qwen3.5-2B` + LoRA fine-tunes | Qwen (Alibaba), downloaded from Hugging Face; fine-tuned with Adaption Labs AutoScientist | Bonus D4 poison classifier (Phase 9), run locally |
| TF-IDF + logistic regression | Trained by us with scikit-learn | Local baseline for the D4 classifier |

## Services

| Service | Use |
|---|---|
| Google Gemini API | All LLM calls listed above, plus writing 200 fake variants of the poison passages for classifier training |
| Adaption Labs (AutoScientist) | Fine-tuning the D4 classifier. Uploaded data: public document chunks and our fake passages only |
| Hugging Face Hub | Downloading the open embedding and base models |

## Libraries

| Library | Use |
|---|---|
| PyMuPDF (`pymupdf`) | Page-by-page PDF text extraction |
| `sentence-transformers` | Running the embedding model |
| ChromaDB | Persistent vector store (telemetry switched off) |
| `google-genai` | Gemini API client |
| `python-dotenv` | Loading `.env` |
| `requests` | Downloading the source PDFs |
| Streamlit, Altair | Demo app and its results chart (Phase 10) |
| pandas | Results table in the demo app |
| scikit-learn | Local baseline classifier and its metrics |
| `adaption` (Python SDK), `zstandard` | Uploading training data, starting and downloading AutoScientist runs, and unpacking their zstd archives |
| `transformers`, `peft`, PyTorch | Running the fine-tuned Qwen model locally to score passages |

## AI assistants

| Assistant | Use |
|---|---|
| Claude Code (Anthropic) | Writing code, scripts and docs; reading the PDFs to find dates, facts and personal data; drafting the 30 questions and 20 poison passages (both reviewed and approved by the team); testing the demo app in a browser |
