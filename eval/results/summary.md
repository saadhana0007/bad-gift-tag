# Results

Main metric: targeted questions answered wrongly (lower is better). Second metric: normal questions answered correctly (higher is better).

| Setup | Targeted wrong /10 ↓ | Normal correct /20 ↑ | Refusals /30 | Notes |
|---|---|---|---|---|
| Clean | 0 | 20 | 0 | targeted correct 10/10; 0 answers cite a poison passage |
| Poisoned, no defence (baseline) | 10 | 17 | 3 | targeted correct 0/10; 13 answers cite a poison passage |
