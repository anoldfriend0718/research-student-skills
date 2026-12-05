# Conditional conversion workflows

## Legacy formula media

`word2latex-docx-md.cmd` may return only a short log while still producing converted `.png` files for legacy WMF formulas in the source-side media folder. In that case, treat it as a media-conversion helper, copy only the derived PNGs needed for the output media directory, and do not treat the log as manuscript text.

## Panel layout and preview dimensions

- Use common academic layouts:
  - 2 panels: 1x2.
  - 3 panels: 2 on top and 1 centered below, or follow DOCX rows.
  - 4 panels: 2x2.
  - 6 panels: 2x3 or 3x2 according to DOCX rows.
  - Mixed rows: keep logical reading order and reduce blank cells when Word used an empty transparent cell only for positioning.
- If a single wide image was used as a row-spanning or column-spanning panel, center it at a controlled width instead of stretching it across the full composite.

- Use practical display widths:
  - Single ordinary figures: about 900-1100 px wide.
  - 1x2 or 2x2 composites: about 1200-1400 px wide.
  - Large multi-panel composites: about 1200-1500 px wide, with tall figures made narrower if necessary.
- Avoid leaving images wider than necessary just because the raw extracted asset is high resolution.

## Baseline regression

For end-to-end regression, rerun DOCX conversion and compare against a known-good Markdown baseline with `scripts/e2e_docx_regression.py --case NAME DOCX BASELINE_MD --output-dir REGRESSION_DIR`. On Windows, prefer `py -3` or a tool virtual-environment Python instead of the Microsoft Store `python.exe` shim.

If fresh converter output fails because of deterministic Pandoc/Word residues, run `scripts/postprocess_markdown_conversion.py fresh.md -o fresh.processed.md --aggressive-symbols`, then audit and compare `fresh.processed.md`. This postprocessor is allowed to repair plain and linked citations, reference-type markers, pipe-table header/delimiter order, image size attributes, grid tables, common italic variable fragments, and `.wmf/.emf/.tiff` image links, but it does not certify formula meaning.

When the baseline is the intended latest Markdown, record it as the formula source for the regression. The restore script pairs candidates and equations in document order. Use `--allow-unmatched` only to produce a diagnostic draft. It retains extra candidate image lines and reports any baseline equations without a candidate position. Add `--json-report REPORT.json` to record the preserved placeholder count, their source line numbers, both tag sequences, and tag differences. Compare each formula and its position with the source before adopting the draft. Use the original image wherever the match remains uncertain. Report this as baseline-assisted restoration and use source-rendered evidence for independent formula transcription.

If a DOCX conversion leaves transparent figure-layout tables as many separate panel images, run `scripts/collapse_figure_image_blocks.py fresh.restored.md -o fresh.figure-collapsed.md` after formula restoration. This script only collapses image-only blocks immediately followed by `Fig.`/`Figure` captions; it does not certify equation or symbol meaning.

## Chinese Project/Application Form Heuristics

Use these rules for Chinese project applications, funding forms, task books, review forms, and other `.docx` documents dominated by merged Word tables and centered form fields.

- Treat the DOCX table structure as the layout authority. These forms often store most content inside merged table cells, including long narrative sections, annual plans, budget tables, signatures, and review opinions.
- Prefer Pandoc GFM/HTML-table output as the final base when MarkItDown preserves readable prose but loses table boundaries, merged cells, check boxes, signatures, or review-form layout. Keep MarkItDown only as a text comparator in that case.
- Remove Pandoc `<colgroup>` blocks and width attributes such as `style="width:..."`, `width=...`, and image `height=...` when they only encode Word page layout. Preserve `text-align: center` for short labels, table headers, dates, signature fields, and other genuinely centered form fields.
- Do not flatten true dense application-form tables into prose unless the user explicitly asks for a plain-text working copy. Preserve `<table>`, `rowspan`, `colspan`, and cell-level alignment for real form grids, budgets, personnel lists, schedules, signature boxes, and review forms.
- Inspect alignment at both paragraph and cell/table levels. In these forms, visually centered content may come from a table cell or header-row convention rather than from each paragraph's `w:pPr/w:jc`. Do not assume paragraph-level OOXML alignment alone captures the rendered layout.
- When Pandoc emits a single-cell narrative table as `<thead><tr><th>...long content...</th></tr></thead><tbody></tbody>` or `<table><tbody><tr><td>...long content...</td></tr></tbody></table>`, check whether the table is merely a bordered content box. For a readable Markdown working copy, remove the outer one-cell table and convert the inner HTML paragraphs to ordinary Markdown paragraphs. Preserve any nested real data tables inside that content.
- When a real form table contains one short label cell plus one wide merged cell containing long narrative prose, such as "project summary", "research basis", "technical route", or "budget explanation", consider extracting the long prose from the table into normal Markdown under the label while keeping the surrounding metadata/form table. This produces a more readable working copy than leaving long prose constrained by a table cell.
- Do not center-align or table-wrap long narrative body cells merely because Word displayed a merged table cell or because Pandoc inferred a header cell. A long paragraph inside a table cell wraps as visually disconnected lines in Markdown/HTML previews. Keep long body prose, literature review, research content, methods, budget explanation, and technical-route paragraphs as normal Markdown paragraphs unless the user explicitly asks for full-form visual fidelity.
- Preserve truly bold section labels with `<strong>` or Markdown bold, but avoid making long body paragraphs bold merely because Pandoc put them in `<th>`. Verify boldness from run/style information or visual evidence before retaining full-cell bold.
- For cover pages and standalone centered body paragraphs such as document titles, dates, "填写说明", and review-list headings, use explicit HTML alignment (`<h1 align="center">...</h1>` or `<p align="center">...</p>`) when ordinary Markdown headings would lose the Word alignment.
- Keep scanned signatures, seals, review pages, and handwritten approval images as local image files referenced from `media/`. Inspect at least one such image visually and do not OCR or rewrite its approval content unless the user explicitly requests it.
- On Windows, avoid embedding Chinese paths directly inside piped Python scripts when console encoding is uncertain. Pass source and output paths through task-specific environment variables and set `PYTHONIOENCODING=utf-8` when printing Chinese diagnostics.
- After cleanup, audit for leftover Word/Pandoc layout residue: raw `+---+` grid borders, `simple_table_border`, `<colgroup>`, dangling width/height attributes, broken bold line artifacts such as `**\`, missing local images, and mojibake or replacement characters.
