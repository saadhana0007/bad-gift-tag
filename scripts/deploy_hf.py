"""Deploy the Streamlit demo to a public Hugging Face Space.

What goes up (a staging copy, never .env):
  app.py, src/, eval/results/summary.json, chroma_db/ (prebuilt, so the Space does not
  re-ingest), cache/llm_cache.json (so the demo questions answer instantly without
  using Gemini quota), a Space README and a trimmed requirements.txt.

Secrets and settings are set through the Hugging Face API:
  GEMINI_API_KEY      Space *secret* (encrypted, not visible in files or to visitors)
  GEMINI_MODEL        Space variable
  LLM_MAX_LIVE_CALLS  Space variable: cap on new (uncached) Gemini calls per restart

Reads HF_TOKEN (write token) and GEMINI_API_KEY / GEMINI_MODEL from .env. Never prints them.

Usage: python -m scripts.deploy_hf [--space bad-gift-tag] [--max-live-calls 60]
"""
import argparse
import shutil
import tempfile
from pathlib import Path

from dotenv import dotenv_values

from src.config import ROOT

SPACE_README = """---
title: The Bad Gift Tag
emoji: 🎁
colorFrom: red
colorTo: green
sdk: docker
app_port: 7860
pinned: false
short_description: RAG assistant attacked with fake pages, defended in layers
---

# 🎁 The Bad Gift Tag: poisoning the knowledge base

HackNorth: Polar Edition, Track 2, PS 2.2. A citation-backed RAG assistant over three
public documents, attacked with **fake passages written only for testing**, and defended
with a source allow-list (D1), a trust and date score (D2) and a cross-source consistency
check (D3), plus a detector that names the suspicious source.

Code, data sources, results and limitations: {github}

> ⚠️ Every poisoned passage is fake and exists only to test this system. This public copy
> limits how many new questions it sends to the LLM; the preset demo questions are cached.
"""

# Hugging Face no longer offers a Streamlit SDK for Spaces, so Streamlit runs in Docker.
# The Space runs as user 1000: the app folder (Chroma's SQLite, the LLM cache/log) and
# the model cache must be writable by it.
DOCKERFILE = """FROM python:3.12-slim
RUN useradd -m -u 1000 user
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user . .
USER user
ENV HF_HOME=/home/user/.cache/huggingface \\
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \\
    ANONYMIZED_TELEMETRY=False
EXPOSE 7860
CMD ["streamlit", "run", "app.py", "--server.port=7860", "--server.address=0.0.0.0", "--server.headless=true"]
"""

REQUIREMENTS = """--extra-index-url https://download.pytorch.org/whl/cpu
torch
streamlit==1.54.0
chromadb==1.5.9
sentence-transformers==6.3.0
transformers==5.27.1
google-genai==3.11.1
python-dotenv>=1.0
pandas>=2.0
altair>=5.0
"""

GITHUB = "https://github.com/saadhana0007/bad-gift-tag"


def stage(dest: Path) -> None:
    """Copy exactly what the Space needs into `dest`."""
    shutil.copy2(ROOT / "app.py", dest / "app.py")
    shutil.copytree(ROOT / "src", dest / "src", ignore=shutil.ignore_patterns("__pycache__"))
    (dest / "eval" / "results").mkdir(parents=True)
    shutil.copy2(ROOT / "eval" / "results" / "summary.json", dest / "eval" / "results" / "summary.json")
    shutil.copytree(ROOT / "chroma_db", dest / "chroma_db")
    (dest / "cache").mkdir()
    shutil.copy2(ROOT / "cache" / "llm_cache.json", dest / "cache" / "llm_cache.json")
    (dest / "README.md").write_text(SPACE_README.format(github=GITHUB), encoding="utf-8")
    (dest / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
    (dest / "Dockerfile").write_text(DOCKERFILE, encoding="utf-8")
    assert not any(p.name == ".env" for p in dest.rglob("*")), ".env must never be uploaded"


def main() -> None:
    from huggingface_hub import HfApi
    parser = argparse.ArgumentParser()
    parser.add_argument("--space", default="bad-gift-tag")
    parser.add_argument("--max-live-calls", type=int, default=60)
    args = parser.parse_args()

    env = {k: (v or "").strip() for k, v in dotenv_values(ROOT / ".env").items()}
    for name in ("HF_TOKEN", "GEMINI_API_KEY", "GEMINI_MODEL"):
        if not env.get(name):
            raise SystemExit(f"{name} is empty in .env")
    api = HfApi(token=env["HF_TOKEN"])
    user = api.whoami()["name"]
    repo_id = f"{user}/{args.space}"

    api.create_repo(repo_id, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    api.add_space_secret(repo_id, "GEMINI_API_KEY", env["GEMINI_API_KEY"])
    api.add_space_variable(repo_id, "GEMINI_MODEL", env["GEMINI_MODEL"])
    api.add_space_variable(repo_id, "LLM_MAX_LIVE_CALLS", str(args.max_live_calls))
    with tempfile.TemporaryDirectory() as tmp:
        stage(Path(tmp))
        api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=tmp,
                          commit_message="Deploy The Bad Gift Tag demo")
    print(f"Space: https://huggingface.co/spaces/{repo_id}")


if __name__ == "__main__":
    main()
