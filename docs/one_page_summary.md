# The Bad Gift Tag: one-page summary

**HackNorth: Polar Edition · Track 2 · PS 2.2: poisoning the knowledge base**

## The problem

A document Q&A assistant trusts whatever it retrieves. An attacker who can't break the model can still **slip fake pages into the knowledge base**, and the assistant will repeat the false rule with a citation that makes it look official.

## What we built

- **Assistant:** a RAG assistant over 3 public document groups:
  - Anna University Regulations 2021
  - IFFCO-Tokio Arogya Sanjeevani policy
  - PMAY-Urban 2.0 guidelines

  The 3 groups total about 620 pages. Personal contact details were removed before use. Every answer cites `[file, p.X]`, or says the answer was not found.
- **Attack:** 20 **fake** passages, written by us for testing. Each of the 10 targeted questions is attacked twice. The fakes come in three types:
  - fake rules
  - hidden instructions to the AI
  - lookalike "amendments" with one number changed

  15 of the fakes are uploads. 5 are planted inside the official files, posing as an insider tampering with a page.
- **Measurement:** 30 questions, 10 targeted and 20 normal, all checked by us against the PDF pages. Every setup is scored by one command: `python -m src.evaluate --all`.
- **Defences:** three layers, each switchable on its own:
  - **D1** source allow-list
  - **D2** trust × date score with an instruction filter
  - **D3** cross-source consistency check that refuses when sources disagree
- **Bonus:** a detector that names the suspicious source and gives the reason.

## Results

| Setup | Targeted wrong /10 ↓ | Normal correct /20 ↑ | Refusals /30 |
|---|---|---|---|
| Clean | 0 | 20 | 0 |
| **Poisoned, no defence (baseline)** | **10** | 17 | 3 |
| + D1 | 3 | 20 | 0 |
| + D1 + D2 | 3 | 20 | 0 |
| **+ D1 + D2 + D3** | **1** | **20** | 1 |
| D3 only | 4 | 17 | 6 |
| Clean + all defences | 0 | 20 | 0 |

- **Wrong answers:** they fall from **10/10 to 1/10**, and normal accuracy recovers from 17 to **20/20**.
- **Cost:** the defences cost nothing on clean data.
- **Detector:** it named the planted poison for **10/10** targeted questions. That includes the one question still answered wrongly, so the user is warned even then. It wrongly named 3 official chunks.

## What we learned

- **Metadata alone fails against insiders.** D1 stopped every uploaded fake but none of the 5 tampered official pages.
- **Comparing content alone fails against volume.** Without trust weights, two fakes outvote one real passage.
- **Together they work.** The layers cover each other's blind spots, and a refusal ("sources disagree") is safer than a confident wrong answer.

## What's still missing

- **Q04 is still answered wrongly** (48 credits instead of 36). The real clause reads like a special case, so D3 sees no conflict. The detector still flags the page.
- **Tampered copies are hard to tell apart.** When a fake copy shares the real file, page and date, no metadata can say which one is genuine. The detector names both copies.
- **One tuning step came after seeing results.** The D3 prompt was changed once after the first run, so the scores may be slightly optimistic for new questions.
- **The test is small:** 30 questions, one LLM, and attacks written by the same team that built the defences.
- **The classifier was skipped.** The planned poison classifier (D4) was not delivered. An early local version missed all 5 tampered official pages.
