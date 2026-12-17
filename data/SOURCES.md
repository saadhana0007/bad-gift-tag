# Data sources

All documents are public and were downloaded on **2026-12-17** with `scripts/download_docs.py`. Page counts come from `scripts/check_pages.py`.

The brief asks for 3+ documents of 50+ pages each. Two of the main documents were shorter than that, so each was paired with a **companion PDF from the same publisher** on the same topic. Each group counts as one document.

| Doc ID | File | Document | Pages | Source URL |
|---|---|---|---|---|
| `anna_r2021` | `anna_r2021.pdf` | Anna University UG Programme – Academic Regulations 2021 (B.E./B.Tech, Affiliated Institutions) | 36 | https://cac.annauniv.edu/aidetails/reg/Approved%20R2021/Undergraduate%20Programme%20-%20Academic%20Regulations%202021.pdf |
| `anna_r2021` | `anna_r2021_cse_curriculum.pdf` | *Companion:* B.E. Computer Science and Engineering – R2021 Curriculum and Syllabi (revised) | 411 | https://cac.annauniv.edu/aidetails/afug_2021_fu/Revised/IandC/B.E.CSE.pdf |
| | | **Group total** | **447** | listed on https://cac.annauniv.edu/aidetails/ai_pg_schedule.html |
| `arogya_sanjeevani` | `arogya_sanjeevani.pdf` | Arogya Sanjeevani Policy (Micro Insurance), IFFCO-Tokio – Policy Wording | 43 | https://www.iffcotokio.co.in/content/dam/iffcotokio/policy-wordings/health/wording-arogya-sanjeevani-mi-itgi.pdf |
| `arogya_sanjeevani` | `arogya_sanjeevani_prospectus.pdf` | *Companion:* Arogya Sanjeevani Policy (Micro Insurance) – Prospectus / Sales Literature (UIN IFFPMIP23040V012223) | 20 | https://www.iffcotokio.co.in/content/dam/iffcotokio/prospectus/health/prospectus_arogya_sanjeevani_ITGI_Micro.pdf |
| | | **Group total** | **63** | |
| `pmay_u2` | `pmay_u2.pdf` | PMAY-Urban 2.0 Scheme Guidelines, September 2024 (Ministry of Housing & Urban Affairs) | 112 | https://pmaymis.gov.in/PMAYMIS2_2024/Operational-Guidelines-of-PMAY-U-2.pdf |
| | | **Group total** | **112** | |

**Total: 3 documents, 5 PDFs, 622 pages.**

## Official dates

The user confirmed these on 2026-12-17. They are used by the trust/date defence (D2) and stored on every chunk as `date`.

| Doc ID | Date used | Evidence | Certainty |
|---|---|---|---|
| `anna_r2021` | **2021-07-01** | Regulations p.1: "applicable to the students admitted… from the academic year 2021-2022 onwards". No publication date is printed, so the day and month are the nominal start of the academic year. | Year certain, day/month estimated |
| `arogya_sanjeevani` | **2024-09-09** | No date is printed in either PDF. The UIN `IFFPMIP23040V012223` points to a product filed in FY 2022-23. The wording uses the 36-month waiting period for pre-existing diseases and the 60-month moratorium from IRDAI's May 2024 health master circular. The PDF metadata shows both files were last saved on 2024-09-09. | Uncertain; best estimate of this version's date |
| `pmay_u2` | **2024-09-01** | The cover (pp.1, 3) reads "Scheme Guidelines, September 2024". p.15 says it is "implemented for 5 years from 01.09.2024". | Certain |

## Personal-data handling

Documents were scanned and personal contact details removed before use. Scanner: `scripts/pii_scan.py`, rules in `src/pii.py`, per-page summary (counts only, no matched text) in `data/pii_report.json`. The user approved the plan on 2026-12-17.

| File | Excluded pages | Redacted on ingested pages |
|---|---|---|
| `anna_r2021.pdf` | none | none |
| `anna_r2021_cse_curriculum.pdf` | none | 20 names (textbook authors in reference lists) |
| `arogya_sanjeevani.pdf` | **24, 25, 26**: Annexure-B, Insurance Ombudsman officials' names, phones and emails | 4 emails (company grievance/support mailboxes, pp. 17–18) |
| `arogya_sanjeevani_prospectus.pdf` | none | 4 emails (same company mailboxes, pp. 13–14) |
| `pmay_u2.pdf` | none | 1 email, 1 phone (Ministry office contact on the back cover, p. 112) |

**Result:** 0 unredacted personal details on pages that will be ingested.

The following are kept:
- **Organisation-level details:** company and ministry names, toll-free numbers and website URLs.
- **Bibliographic numbers:** ISBNs, ASINs and DOIs in textbook references. They are not treated as phone numbers.

## Notes

- **Page numbers in citations are PDF page numbers** (1-based, as shown in a PDF viewer). For the regulations and the policy wording they match the printed "Page X of Y". In `pmay_u2.pdf` the printed numbers start later, e.g. PDF p.17 is printed as page 3.
- `pmay_u2.pdf` pages 2, 4, 6, 8 and 111 have almost no extractable text (blank or image-only pages).
- The CSE curriculum is large (411 pages) and is mostly course syllabi. Questions and poison for `anna_r2021` should target the regulations PDF, where the attendance, credit, grading and duration rules live.
