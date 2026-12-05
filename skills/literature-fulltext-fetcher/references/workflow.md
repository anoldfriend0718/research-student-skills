# Literature Full-Text Workflow

1. Identify the source and the requested action. If the input is a local directory, look for `download_queue.tsv` and `cnki_link_audit.tsv` first.
2. Use `$cnki-live-session-pdf-downloader` for a CNKI queue or known CNKI page. Use `$sciencedirect-live-session-fetcher` for supported publisher pages where the user has authorized a live browser session. Check the delegated skill's supported hosts and probe one item first.
3. Use `$nature-downloader` for confirmed DOI, PMID, exact title, eligible article URLs, and its supported public full-text routes. Resolve ambiguous titles or broad keywords through scholarly discovery first. If the request is metadata-only, stop once the requested records are verified. Export citation data only from a source that can provide the requested format.
4. For reading or translation of a supplied PDF, local HTML or pasted text, use the available document or text-reading tools. If the user provides only a DOI or URL and the full text is needed, resolve and obtain an authorized copy first. Review equations, tables, figures and captions against the available source as the task warrants.
5. Record the selected workflow and the actual outcome. Cite a local PDF/CAJ as downloaded only after verifying the saved file and its header.

Use the user's authorized browser and provider access. The user completes any manual login, CAPTCHA or institutional authorization.
