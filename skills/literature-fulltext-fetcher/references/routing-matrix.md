# Routing Matrix

| Input and intent | Workflow | Delegate skill |
|---|---|---|
| A directory contains both `download_queue.tsv` and `cnki_link_audit.tsv` | `cnki-live-session` | `$cnki-live-session-pdf-downloader` |
| A CNKI URL or an explicit CNKI/知网/CAJ acquisition request | `cnki-live-session` | `$cnki-live-session-pdf-downloader` |
| Supported publisher URL or named publisher with download or explicit browser-session intent | `publisher-live-session` | `$sciencedirect-live-session-fetcher` |
| DOI, PMID, exact title, arXiv, PubMed Central, Nature/Science/Cell article URL, or public full-text request | `academic-metadata-fulltext` | `$nature-downloader` |
| Topic keywords used to discover papers | `academic-metadata-fulltext` | Identify the papers first, then use `$nature-downloader` when full text is requested |
| Existing PDF, HTML or pasted text with reading/translation intent, or a directory with PDF files and no explicit acquisition request | `reader-postprocess` | Direct reading of the available material |
| Source and action are unclear | `manual-clarification` | Clarify the missing input |

The complete CNKI queue takes priority. Reading intent for an existing artifact comes next. Reading intent with only a DOI or an arXiv URL still requires acquisition if full text is unavailable. Match URL hosts by exact domain or subdomain. The selected workflow still checks current browser authorization and provider support before any download.
