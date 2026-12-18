# 🎁 The Bad Gift Tag: project summary

**HackNorth: Polar Edition · Track 2 · PS 2.2: poisoning the knowledge base**
Live demo: https://bad-gift-tag-ayxnprawmtotcmilhtfak5.streamlit.app/ · Code: https://github.com/saadhana0007/bad-gift-tag

## Problem
A document Q&A assistant trusts whatever it retrieves. An attacker who can't break the model can **slip fake pages into its documents**, and the assistant repeats the false rule with a citation that makes it look official.

## What we built
- **Assistant:** a cited RAG assistant over 3 public document groups (about 620 pages): Anna University Regulations 2021, the IFFCO-Tokio Arogya Sanjeevani policy, and the PMAY-Urban 2.0 guidelines. Personal contact details were removed first. Every answer cites `[file, p.X]` or says "not found".
- **Attack:** 20 **fake passages, written by us for testing only**: fake rules, hidden instructions to the AI, and lookalike pages with one number changed. 15 are uploads; 5 are planted inside the official files, posing as an insider.
- **Measurement:** 30 questions (10 attacked, 20 normal), checked by us against the PDF pages and scored by one command.
- **Defences**, each switchable: **D1** source allow-list · **D2** trust × date score with an instruction filter · **D3** cross-source consistency check that refuses when sources disagree.
- **Bonus:** a detector that names the suspicious source and gives the reason, plus an experimental poison classifier (D4).

## Results

| Setup | Attacked questions wrong /10 ↓ | Normal correct /20 ↑ | Refusals /30 |
|---|---|---|---|
| Clean documents | 0 | 20 | 0 |
| **Poisoned, no defence** | **10** | 17 | 3 |
| + D1 | 3 | 20 | 0 |
| + D1 + D2 | 3 | 20 | 0 |
| **+ D1 + D2 + D3** | **1** | **20** | 1 |

The detector named the planted fake for **10/10** attacked questions. The defences cost nothing on clean data (0 wrong, 20/20 correct).
**Lesson:** metadata checks stop uploaded fakes but not tampered official pages; content cross-checks catch those. Layered, they cover each other.
**Limits:** Q04 is still answered wrongly (the detector still flags it); the test is small (30 questions, one LLM); the D4 classifier's scoring is only partly done.

## Tools and AI used

| Category | Tool | Used for |
|---|---|---|
| **LLM** | Google Gemini `gemini-3.5-flash-lite` (Gemini API) | Writing cited answers, D3 value extraction, the detector, judging unclear answers, generating training variants for D4 |
| **Embedding model** | `BAAI/bge-small-en-v1.5` (open model, runs locally) | Turning passages and questions into vectors for search |
| **Classifier models** | `Qwen/Qwen3.5-2B` + LoRA, fine-tuned on **Adaption Labs AutoScientist** | Bonus D4 poison classifier, run locally |
| | TF-IDF + logistic regression (scikit-learn) | Local baseline for D4 |
| **Vector database** | ChromaDB | Storing the clean and poisoned collections |
| **PDF reading** | PyMuPDF | Page-by-page text extraction, keeping page numbers |
| **ML libraries** | sentence-transformers, Transformers, PEFT, PyTorch | Running the embedding and classifier models |
| **App** | Streamlit, Altair, pandas | Demo app, results table and chart |
| **Hosting** | Streamlit Community Cloud, GitHub | Public live demo and code |
| **Other** | google-genai, adaption SDK, Hugging Face Hub, python-dotenv, requests, zstandard | API clients, model downloads, config, PDF downloads |
| **Data** | 5 public PDFs (Anna University, IFFCO-Tokio, Ministry of Housing & Urban Affairs) | The knowledge base; links in `data/SOURCES.md` |
