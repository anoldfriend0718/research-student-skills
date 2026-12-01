# Author markers, citations and bibliography labels

Read this reference when author affiliations or numeric references survive Word conversion poorly. Treat conversion repair separately from a journal-style change. Do not impose Nature-style superscripts or reorder references.

## Establish the source semantics

- Inspect the title/author block, affiliation lines and correspondence/equal-contribution notes together. Letters or numbers immediately after author names can be affiliation markers; `*`, dagger and double dagger can identify correspondence or equal contribution. The same symbols elsewhere can be mathematical operators. A baseline source star followed by a correspondence note may be normalized into the author's marker group, but record that it was baseline in Word.
- Inspect `w:instrText`/`w:fldSimple` for `EN.CITE`, `EN.CITE.DATA` and `EN.REFLIST`, and resolve the bibliography paragraph style through `word/styles.xml`. EndNote Bibliography is not a chapter heading. A field result is useful evidence; do not fabricate CWYW fields or modify the DOCX/library.
- Distinguish field-backed citations from bare superscript runs. Numeric `<sup>` text alone does not establish a citation: scientific exponents, charges, `sp²`/`sp³`, ordinals and footnotes can look similar. Preserve scientific superscripts and all math spans. Review ambiguous numeric superscripts instead of converting them globally.

## Stable working-copy representation

- Keep source in-text citations, including superscripts, group punctuation and ranges, unless the user asks for restyling. Examples: `<sup>2,4–6</sup>` remains one group; `[2, 4–6]` retains the same labels. Expanding ranges is allowed only inside an audit, never in the manuscript.
- Inside an explicit References/Bibliography section, use one paragraph per entry with a literal `[n]` label. Preserve the original number, author order and bibliographic text. Avoid `n.` Markdown ordered lists, which can restart or renumber, and `## n.` pseudoheadings, which pollute navigation.
- For a predictable local target use a separate line `<a id="ref-n"></a>` immediately before the `[n]` paragraph. This anchor does not require Markdown inside an HTML element. If source links exist, preserve their target; check conflicts and dangling links. In-text hyperlinks are optional, not a requirement for the repair.
- For confirmed author-marker groups in an HTML-capable renderer, prefer one plain HTML token such as `<sup>a,*</sup>`. Keep commas separating authors outside the token. Inside `<sup>`, use literal characters, not Markdown emphasis or Markdown links. Do not move affiliation labels or stars using a whole-document regex.
- If the actual preview splits HTML superscripts, first verify the renderer's supported notation. A confirmed author/affiliation marker can use one math token such as `${}^{\mathrm{a},*}$` when that renderer supports math. Convert both the author's label and its affiliation label consistently. A confirmed numeric citation can use `[n]` if the user accepts that working-copy format. Any such change needs source-verified field/result correspondence or a reviewed per-occurrence mapping, and must preserve citation-group order, ranges and punctuation. This is an explicit rendering adaptation; the helper's default preserves source in-text style. Never convert every numeric superscript to brackets because scientific exponents may share the same numbers.
- Do not silently deduplicate, fill gaps, renumber, sort, infer missing bibliographic fields, or map references by guessed title/author. Duplicate labels/anchors, gaps, descending order, missing footnotes and dangling citations remain audit findings.

## Tool and limitations

`scripts/academic_numbering.py` is a standard-library-only helper. It defaults to audit/dry-run; mutation requires `--apply -o NEW.md`. It rejects input/output identity, an existing output, and an audit path colliding with inputs. `--json-report` writes an inspectable audit with original/proposed statistics and hashes. `--docx` adds read-only field/style evidence. The helper recognizes explicit English or Chinese bibliography section labels; use `--references-line N` only after verifying a different source heading. It will not reconstruct automatically numbered Word labels absent from the Markdown.

```powershell
py -3 scripts/academic_numbering.py input.md --docx source.docx --json-report work/numbering-dry-run.json
py -3 scripts/academic_numbering.py input.md --docx source.docx --apply -o derived.md --json-report work/numbering-applied.json
py -3 scripts/audit_markdown_conversion.py derived.md --json-report work/conversion-audit.json
py -3 scripts/test_academic_numbering.py
```

Run the existing structural audit as well: the numbering helper does not certify equations, scientific content, reference accuracy or a preview renderer. Its citation check recognizes numeric brackets and superscripts conservatively; ordinary quantitative brackets may need manual classification. It masks fenced/indented code, inline code and common LaTeX math delimiters. Unrecognized custom markup, inherited Word run styles and nonnumeric citation systems need manual source inspection. Unsupported or ambiguous bibliography forms are reported, not guessed. Non-contiguous author symbols without a matching frontmatter note remain unchanged.

Inspect the target preview around the author line, correspondence notes, a multi-citation/range group and the reference section. Verify no bibliography entry became a heading/list and that any source in-text links reach the intended entry. A successful parser or audit is not evidence of rendered appearance.
