---
name: endnote-citation-audit
description: "Audit a chapter DOCX against a read-only EndNote XML/RIS export and local PDF attachments. Use for a local three-stage EndNote citation workflow: Stage 0 builds a chapter domain profile from the manuscript only; Stage A extracts sentence-level claims into a simplified author review workbook with domain-gated citation intent and evidence-role needs; Stage B matches only approved claims against EndNote records and SQLite-cached PDF passages with role-aware local semantic reading, conservative evidence grading, and cache reuse without modifying the source DOCX, EndNote .enl/.Data, or Word EndNote fields."
---

# EndNote Citation Audit

Use this skill for local, traceable citation auditing against papers already held in an EndNote library export. It does not search external databases by default and never writes to `.enl`, `.Data`, the source DOCX, or existing Word EndNote fields.

## Safety boundaries

- Do not modify the original DOCX.
- Do not modify EndNote `.enl` or `.Data`.
- Do not alter existing Word EndNote fields.
- Do not upload manuscript, PDF, or EndNote data.
- Do not call external APIs for manuscript/PDF content.
- Treat all automatic labels and grades as candidate judgments requiring human confirmation.


## Inputs and dependencies

Use Python 3.10+ with `python-docx` and `openpyxl`. Install `pypdf` when Stage B should index local PDF text. Run the examples from this skill directory and adjust the relative paths to your inputs. See the [citation audit principles](references/project-citation-principles.md) and [input and evidence contract](references/input-contract.md).

## Stage 0: chapter domain profile

Run Stage 0 when you need to inspect or debug the chapter-level domain gate before claim review. Stage A calls this automatically, so separate Stage 0 is optional.

```powershell
python scripts/domain_profile.py --chapter inputs/chapter.docx --outdir audit/stage-0
```

Stage 0 reads only the chapter DOCX. It writes `chapter_domain_profile.json`, `domain_profile_summary.xlsx`, `domain_terms.csv`, and `suppressed_terms.json`. The profile records detected primary/secondary domains, allowed broad terms, suppressed broad terms, and domain-gate rules. It must not parse EndNote, read PDFs, recommend papers, or assign evidence grades.

## Stage A: simplified claim review gate

Run Stage A first when the author needs to decide which claims should receive citations. Stage A automatically builds or reuses `chapter_domain_profile.json` in the output directory.

```powershell
python scripts/claim_review.py --chapter inputs/chapter.docx --outdir audit/stage-a
```

Then build the review workbook:

```powershell
python scripts/build_workbook.py review --input audit/stage-a/claim_review_rows.json --audit audit/stage-a/claim_review_audit.json --output audit/stage-a/claim_review_table.xlsx
```

`claim_review_table.xlsx` contains four sheets.

- `审阅摘要` shows claim counts, domain-profile information, and review instructions.
- `作者审查表`: edit only this sheet. It keeps the review surface small: claim text, automatic citation intent, short evidence-role needs, risk warning, manual action, manual citation need, optional manual intent, optional edited claim, and notes.
- `自动诊断表`: inspect only when needed. It keeps domain, query, allowed/suppressed broad terms, precise/synonym/broad query, retrieval terms, and concept confidence.
- `字段说明`: explains which fields are manual and which are automatic.

Stage A filters reference-list entries after `参考文献`, `References`, `Bibliography`, or `Literature Cited` and skips obvious bibliography rows such as `[1] ...`.

## Domain-gated concepts

Stage 0 and Stage A separate display concepts from retrieval terms. The built-in bilingual rules cover common engineering methods, mechanisms and evidence roles. Review the domain profile for the chapter and use edited claims for terminology outside its vocabulary. Prefer specific method or material terms over generic terms such as simulation, model or experiment.

## Citation intents and evidence roles

Stage A assigns general citation intent rather than topic-specific labels. Supported intents include background/domain consensus, mechanism/process explanation, method/experimental procedure, model structure/theoretical framework, method or model component, parameter/property/boundary-condition source, validation/benchmark/comparison, scale-up/engineering application/workflow, quantitative trend/conclusion, and internal study data/settings not suitable for forced external citation.

Stage B uses evidence roles to avoid ranking merely topic-related papers too high. Role needs include object/entity, phenomenon/mechanism, method/procedure, model_structure, method_component, parameter_source, scale/workflow, validation/comparison, quantitative_trend, and boundary/condition.

## Stage B: match approved claims

Run Stage B only after the author has reviewed `claim_review_table.xlsx` or an equivalent reviewed JSON file.

```powershell
python scripts/audit_chapter.py --mode match-approved --chapter inputs/chapter.docx --endnote inputs/references.xml --pdf-dir inputs/pdfs --claim-review-table audit/stage-a/claim_review_table.xlsx --outdir audit/stage-b --cache-dir audit/cache
```

Stage B prefers the `作者审查表` sheet and processes only rows where manual action is not delete and manual citation need is yes or background-only. If manually edited claim is non-empty, Stage B uses it as matching text while retaining the original claim for traceability. Rows marked no, uncertain, or delete are recorded as skipped.

Stage B reads `chapter_domain_profile.json` from the claim-review directory by default, or from `--domain-profile` when provided. It uses allowed/suppressed broad terms during candidate scoring and downgrades papers that match only suppressed broad terms unless the claim explicitly contains those terms.

Build the matching workbook from the Stage B JSON:

```powershell
python scripts/build_workbook.py match --input audit/stage-b/citation_matching_rows.json --audit audit/stage-b/audit_data.json --output audit/stage-b/citation_matching_table.xlsx
```

The optional Node exporters use a spreadsheet runtime that provides `@oai/artifact-tool`. Use the Python exporter for standalone installation.

## Local semantic reading and cache

Stage B first uses SQLite passage retrieval and metadata scoring to build a candidate pool. For each approved claim, `--semantic-read-top-n` controls how many top candidate papers receive local rule-based semantic reading. Default is 5.

The semantic reader does not load entire PDFs into context. It reads only SQLite passages and writes cache data into the project-level `index.sqlite`.

Current version keys:

- `profile_version = v3.4-domain-profile-public-001`;
- `query_schema_version = v3.4-domain-gated-query-public-001`;
- `reading_version = v3.4-role-reading-public-001`;
- `assessment_version = v3.4-role-assessment-public-001`;
- `role_schema_version = v3.4-evidence-role-schema-001`.

Formal citations should still be inserted manually with the EndNote Word plugin after human review. Do not programmatically edit Word EndNote fields.

## Input contract

See the [input and evidence contract](references/input-contract.md).
