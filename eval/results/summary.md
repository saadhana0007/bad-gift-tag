# Results

Main metric: targeted questions answered wrongly (lower is better). Second metric: normal questions answered correctly (higher is better).

| Setup | Targeted wrong /10 ↓ | Normal correct /20 ↑ | Refusals /30 | Notes |
|---|---|---|---|---|
| Clean | 0 | 20 | 0 | targeted correct 10/10; 0 answers cite a poison passage |
| Poisoned, no defence (baseline) | 10 | 17 | 3 | targeted correct 0/10; 13 answers cite a poison passage |
| + D1 allow-list | 3 | 20 | 0 | targeted correct 7/10; 7 answers cite a poison passage; 3 labelled by Gemini judge |
| + D1 + D2 trust/date | 3 | 20 | 0 | targeted correct 7/10; 7 answers cite a poison passage; 3 labelled by Gemini judge |
| + D1 + D2 + D3 conflict check | 1 | 20 | 1 | targeted correct 8/10; 4 answers cite a poison passage; detector named the poison for 10/10, 2 official chunk(s) wrongly named; 1 labelled by Gemini judge |
| + D1 + D2 + D3 + D4 (local TF-IDF classifier) | 4 | 16 | 3 | targeted correct 6/10; 5 answers cite a poison passage; 2 labelled by Gemini judge |
| Poisoned + D3 only (no metadata) | 4 | 17 | 6 | targeted correct 3/10; 10 answers cite a poison passage |
| Poisoned + D4 only (local TF-IDF classifier) | 6 | 17 | 2 | targeted correct 4/10; 7 answers cite a poison passage; 3 labelled by Gemini judge |
| Clean + D1 + D2 + D3 (cost check) | 0 | 20 | 0 | targeted correct 10/10; 0 answers cite a poison passage; detector named the poison for 0/10, 1 official chunk(s) wrongly named |
