# Troubleshooting

## The Router Chooses the Wrong Workflow

Run the classifier explicitly and inspect the reason:

```powershell
python scripts/route_literature_request.py --url <url>
python scripts/route_literature_request.py --input-dir <dir>
python scripts/route_literature_request.py --query "<request>"
```

Apply precedence from `routing-matrix.md`: CNKI queue directories first, reading intent for existing artifacts second, CNKI source before generic publishers.

## CNKI Direct Download Fails

Use `$cnki-live-session-pdf-downloader`. CNKI `bar.cnki.net` links can return login pages or `来源应用不正确` when opened directly. The correct route is detail page -> visible `PDF下载` / `CAJ下载` click in the user's authorized browser.

## Publisher Download Shows Bot Check or Login

Use `$sciencedirect-live-session-fetcher` only after the user manually signs in and passes verification. Do not script around bot checks, CAPTCHA, or entitlement pages.

## Nature / Science / Cell Request Is Ambiguous

- If the user wants discovery, metadata, citation files, public full-text routes, or DOI resolution: identify the paper first and use `$nature-downloader` if full text is requested.
- If the user already has an artifact or asks for translation/精读/中英对照: read or translate the available material directly. If only a DOI or URL is available, obtain the full text through an authorized route first.
- If the user explicitly has a live browser session and wants PDF saving from a publisher page: use `$sciencedirect-live-session-fetcher` when the publisher route is supported.

## Saved File Is HTML, Too Small, or Missing

The delegated downloader must not mark success. Run that skill's validation script and inspect the browser/session state. For CNKI, verify PDF/CAJ/KDH headers. For publisher live-session downloads, verify `%PDF-` and the fetcher's summary files.

## Slow Download or Shifted Files

Stop the batch and audit adjacent rows. Slow browser downloads can finish during the next item. Match by original filename, suggested filename, file size, modification time, and PDF text/title where possible. Quarantine mismatches instead of deleting them.

## Offline Validation Cannot Find a Delegate

Run the validator with the router and its three documented delegates under the same skills parent directory. Their folder names and `SKILL.md` names should match the delegates in the manifest.
