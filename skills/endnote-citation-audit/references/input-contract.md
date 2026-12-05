# Input and evidence contract

## Stage A: claim review

Required inputs:

- chapter DOCX;
- output directory.

Forbidden in Stage A:

- EndNote XML/RIS parsing;
- PDF reading;
- SQLite passage retrieval;
- paper recommendation;
- evidence support grading.

Stage A output files:

- `claim_review_table.xlsx`
- `claim_review_rows.json`
- `claim_review_rows.csv`
- `claim_segments.csv`
- `claim_segments.json`
- `claim_review_audit.json`
- a review DOCX copy containing a claim-review appendix

Author-editable decision columns:

- manual action;
- manual confirmation of whether citation is needed;
- manually edited claim;
- manual merge/split note;
- manual note.

The Stage-B status column is automatic. Stage B recomputes processing status from the manual action and manual citation-need columns. The latter starts blank and must be filled by the author for each approved claim.

## Stage B: approved-claim matching

Required inputs:

- chapter DOCX;
- EndNote XML/RIS;
- reviewed Stage A workbook or reviewed JSON;
- project-level SQLite PDF passage cache directory;
- output directory.

Stage B must process only claims whose manual action is not delete and whose manual citation-need confirmation is yes or background-only. If a manually edited claim exists, use the edited claim as matching text and keep the original claim in all outputs.

Skipped claims must be recorded with skip reasons.

## Local semantic reading cache

`index.sqlite` must include or create these tables:

- `paper_reading_cache`
- `claim_paper_assessments`
- `reading_prompt_versions`

The version keys in the skill entry and scripts identify the active reading and assessment rules.

Cache invalidation rules:

- PDF path, size, or mtime changes invalidate related reading and assessment keys.
- Claim text changes invalidate claim-paper assessments through the claim hash.
- Reading-version or assessment-version changes invalidate the corresponding cached results.
- EndNote metadata changes are upserted into the records table.

## Read-only guarantees

The workflow must not modify:

- the source DOCX;
- EndNote `.enl`;
- EndNote `.Data`;
- Word EndNote fields.

The workflow may create:

- derived DOCX review copies;
- XLSX/CSV/JSON audit files;
- SQLite cache files outside EndNote directories.
