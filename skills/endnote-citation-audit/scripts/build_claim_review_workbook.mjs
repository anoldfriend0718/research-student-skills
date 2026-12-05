#!/usr/bin/env node
import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

function arg(name, fallback = "") {
  const idx = process.argv.indexOf(name);
  return idx >= 0 && idx + 1 < process.argv.length ? process.argv[idx + 1] : fallback;
}
function asText(value) {
  if (value === undefined || value === null) return "";
  if (Array.isArray(value)) return value.join("; ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
function col(idx) {
  let n = idx + 1;
  let s = "";
  while (n > 0) {
    const m = (n - 1) % 26;
    s = String.fromCharCode(65 + m) + s;
    n = Math.floor((n - 1) / 26);
  }
  return s;
}
function setHeader(sheet, title, lastCol, version = "v3.4") {
  sheet.getRange(`A1:${lastCol}1`).merge();
  sheet.getRange("A1").values = [[title]];
  sheet.getRange(`A1:${lastCol}1`).format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 14 }, horizontalAlignment: "center", verticalAlignment: "center" };
}
function addTable(sheet, headers, rows, tableName) {
  const matrix = rows.map((row) => headers.map((header) => asText(row[header])));
  const last = col(headers.length - 1);
  const dataLastRow = matrix.length + 3;
  sheet.getRange(`A3:${last}3`).values = [headers];
  sheet.getRange(`A3:${last}3`).format = { fill: "#D9EAF7", font: { bold: true, color: "#17365D" }, horizontalAlignment: "center", verticalAlignment: "center", wrapText: true };
  if (matrix.length) {
    sheet.getRange(`A4:${last}${dataLastRow}`).values = matrix;
    const region = sheet.getRange(`A3:${last}${dataLastRow}`);
    region.format.borders = { preset: "all", style: "thin", color: "#D5DCE5" };
    region.format.wrapText = true;
    region.format.verticalAlignment = "top";
    sheet.tables.add(`A3:${last}${dataLastRow}`, true, tableName);
  }
  sheet.freezePanes.freezeRows(3);
  return { last, dataLastRow };
}

const inputPath = arg("--input");
const auditPath = arg("--audit");
const outputPath = arg("--output");
const previewPath = arg("--preview");
if (!inputPath || !auditPath || !outputPath) throw new Error("Usage: build_claim_review_workbook.mjs --input claim_review_rows.json --audit claim_review_audit.json --output claim_review_table.xlsx");
const rows = JSON.parse(await fs.readFile(inputPath, "utf8"));
const audit = JSON.parse(await fs.readFile(auditPath, "utf8"));
if (!Array.isArray(rows)) throw new Error("--input must be claim_review_rows.json array");

const H = {
  claimId: "claim ID",
  para: "\u6bb5\u843d\u7f16\u53f7",
  section: "\u7ae0\u8282\u4f4d\u7f6e",
  claim: "claim \u539f\u6587",
  core: "claim \u6838\u5fc3\u53e5",
  type: "claim \u7c7b\u578b",
  domain: "claim \u9886\u57df\u5224\u65ad",
  intent: "\u5f15\u7528\u610f\u56fe",
  autoIntent: "\u81ea\u52a8\u5f15\u7528\u610f\u56fe",
  manualIntent: "\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe",
  evidenceRoles: "\u8bc1\u636e\u89d2\u8272\u9700\u6c42",
  evidenceRolesShort: "\u8bc1\u636e\u89d2\u8272\u9700\u6c42\uff0c\u7b80\u5199",
  nextSuggestion: "\u540e\u7eed\u5339\u914d\u5efa\u8bae",
  concepts: "\u68c0\u7d22\u6982\u5ff5",
  conceptSource: "\u68c0\u7d22\u6982\u5ff5\u6765\u6e90",
  confidence: "\u68c0\u7d22\u6982\u5ff5\u7f6e\u4fe1\u5ea6",
  autoNeed: "\u662f\u5426\u5efa\u8bae\u5916\u90e8\u5f15\u7528\uff08\u81ea\u52a8\uff09",
  noReason: "\u4e0d\u5b9c\u5916\u90e8\u5f15\u7528\u539f\u56e0",
  internalRisk: "\u672c\u7814\u7a76\u8bbe\u5b9a\u98ce\u9669",
  action: "\u4eba\u5de5\u64cd\u4f5c",
  manualNeed: "\u4eba\u5de5\u786e\u8ba4\u662f\u5426\u9700\u8981\u5f15\u7528",
  editedClaim: "\u4eba\u5de5\u4fee\u6539\u540e\u7684 claim",
  mergeSplit: "\u4eba\u5de5\u5408\u5e76/\u62c6\u5206\u8bf4\u660e",
  note: "\u4eba\u5de5\u5907\u6ce8",
  usedBroadFallback: "\u662f\u5426\u4f7f\u7528 broad fallback",
  allowedBroad: "allowed broad terms",
  suppressedBroad: "suppressed broad terms",
  suppressedHits: "\u88ab\u6291\u5236\u7684\u6cdb\u5316\u8bcd",
};

const authorHeaders = [
  H.claimId, H.section, H.claim, H.core, H.autoNeed, H.autoIntent, H.evidenceRolesShort, H.noReason,
  H.action, H.manualNeed, H.manualIntent, H.editedClaim, H.note,
];
const diagnosticHeaders = [
  H.claimId, H.para, H.section, H.claim, H.type, H.domain, H.autoIntent, H.evidenceRoles, H.concepts, H.conceptSource,
  "precise query", "synonym query", "broad query", "retrieval terms", "phenomenon", "entity", "relationship", "context", "boundary",
  H.usedBroadFallback, H.allowedBroad, H.suppressedBroad, H.suppressedHits, H.confidence, H.nextSuggestion, H.internalRisk, H.noReason,
];

const workbook = Workbook.create();
const summary = workbook.worksheets.add("\u5ba1\u9605\u6458\u8981");
const author = workbook.worksheets.add("\u4f5c\u8005\u5ba1\u67e5\u8868");
const diagnostic = workbook.worksheets.add("\u81ea\u52a8\u8bca\u65ad\u8868");
const rules = workbook.worksheets.add("\u5b57\u6bb5\u8bf4\u660e");
for (const sheet of [summary, author, diagnostic, rules]) sheet.showGridLines = false;

summary.getRange("A1:F1").merge();
summary.getRange("A1").values = [["EndNote \u5f15\u7528\u6838\u67e5 v3.4 - Stage 0 domain-profile + \u7cbe\u7b80 claim \u5ba1\u9605"]];
summary.getRange("A1:F1").format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 16 }, horizontalAlignment: "center", verticalAlignment: "center" };
summary.getRange("A3:B15").values = [
  ["\u751f\u6210\u65f6\u95f4\u0028UTC\u0029", audit.generated_at_utc ?? ""],
  ["claim \u603b\u6570", audit.counts?.claims ?? rows.length],
  ["\u81ea\u52a8\u5efa\u8bae\u5916\u90e8\u5f15\u7528", audit.counts?.auto_external_yes ?? 0],
  ["\u81ea\u52a8\u4e0d\u5efa\u8bae\u5916\u90e8\u5f15\u7528", audit.counts?.auto_external_no ?? 0],
  ["detected primary domains", (audit.domain_profile?.detected_primary_domains ?? []).join("; ")],
  ["detected secondary domains", (audit.domain_profile?.detected_secondary_domains ?? []).join("; ")],
  ["allowed broad terms", (audit.domain_profile?.allowed_broad_terms ?? []).join("; ")],
  ["suppressed broad terms", (audit.domain_profile?.suppressed_broad_terms ?? []).join("; ")],
  ["\u7ae0\u8282 DOCX", `${audit.source_files?.chapter?.path ?? ""}\n${audit.source_files?.chapter?.sha256 ?? ""}`],
  ["Stage 0", audit.outputs?.chapter_domain_profile_json ?? ""],
  ["\u53ea\u8bfb\u8bf4\u660e", audit.readonly_guarantee ?? ""],
  ["\u4e0b\u4e00\u6b65", audit.manual_gate?.next_step ?? "\u4eba\u5de5\u5ba1\u9605 Sheet 1 \u540e\u518d\u8fdb\u5165\u6587\u732e\u5339\u914d\u3002"],
  ["\u586b\u5199\u63d0\u9192", "\u4f5c\u8005\u53ea\u9700\u8981\u4fee\u6539 Sheet 1\uff1bSheet 2 \u4ec5\u7528\u4e8e\u8ffd\u6eaf\u81ea\u52a8\u8bca\u65ad\u3002"],
];
summary.getRange("A3:A15").format = { fill: "#E8EEF5", font: { bold: true }, wrapText: true, verticalAlignment: "center" };
summary.getRange("A3:B15").format = { borders: { preset: "all", style: "thin", color: "#CBD5E1" }, wrapText: true, verticalAlignment: "center" };
summary.getRange("A:A").format.columnWidth = 32;
summary.getRange("B:B").format.columnWidth = 110;

setHeader(author, "\u4f5c\u8005\u5ba1\u67e5\u8868\uff08v3.4\uff09- \u53ea\u4fee\u6539\u672c\u8868\u7684\u4eba\u5de5\u51b3\u7b56\u5217", col(authorHeaders.length - 1));
const authorInfo = addTable(author, authorHeaders, rows, "AuthorClaimReviewV34");
if (rows.length) {
  const dataLast = authorInfo.dataLastRow;
  const actionIdx = authorHeaders.indexOf(H.action);
  const manualNeedIdx = authorHeaders.indexOf(H.manualNeed);
  const manualIntentIdx = authorHeaders.indexOf(H.manualIntent);
  const autoNeedIdx = authorHeaders.indexOf(H.autoNeed);
  author.getRange(`${col(actionIdx)}4:${col(actionIdx)}${dataLast}`).dataValidation = { rule: { type: "list", values: ["\u4fdd\u7559", "\u5220\u9664", "\u4fee\u6539", "\u5408\u5e76", "\u62c6\u5206", "\u8865\u5145", "\u6682\u7f13"] } };
  author.getRange(`${col(manualNeedIdx)}4:${col(manualNeedIdx)}${dataLast}`).dataValidation = { rule: { type: "list", values: ["\u662f", "\u5426", "\u4ec5\u80cc\u666f\u5f15\u7528", "\u6682\u4e0d\u786e\u5b9a"] } };
  author.getRange(`${col(manualIntentIdx)}4:${col(manualIntentIdx)}${dataLast}`).dataValidation = { rule: { type: "list", values: ["\u80cc\u666f/\u9886\u57df\u5171\u8bc6", "\u673a\u7406/\u8fc7\u7a0b\u89e3\u91ca", "\u65b9\u6cd5/\u5b9e\u9a8c\u6d41\u7a0b", "\u6a21\u578b\u7ed3\u6784/\u7406\u8bba\u6846\u67b6", "\u65b9\u6cd5\u7ec4\u4ef6/\u6a21\u578b\u7ec4\u4ef6", "\u53c2\u6570/\u7269\u6027/\u8fb9\u754c\u6761\u4ef6\u6765\u6e90", "\u9a8c\u8bc1/benchmark/\u5bf9\u6bd4\u5bf9\u8c61", "\u5c3a\u5ea6\u8f6c\u5316/\u5de5\u7a0b\u5e94\u7528/\u5de5\u4f5c\u6d41", "\u5b9a\u91cf\u8d8b\u52bf/\u7ed3\u8bba", "\u672c\u7814\u7a76\u6570\u636e/\u8bbe\u5b9a\uff0c\u4e0d\u5b9c\u5916\u90e8\u5f15\u7528"] } };
  author.getRange(`${col(autoNeedIdx)}4:${col(autoNeedIdx)}${dataLast}`).conditionalFormats.add("containsText", { text: "\u5426", format: { fill: "#FCE4D6", font: { color: "#9C0006" } } });
  author.getRange(`${col(autoNeedIdx)}4:${col(autoNeedIdx)}${dataLast}`).conditionalFormats.add("containsText", { text: "\u662f", format: { fill: "#E2F0D9", font: { color: "#385723" } } });
}
const authorWidths = new Map([[H.claimId, 10], [H.section, 24], [H.claim, 62], [H.core, 48], [H.autoNeed, 18], [H.autoIntent, 30], [H.evidenceRolesShort, 34], [H.noReason, 42], [H.action, 14], [H.manualNeed, 20], [H.manualIntent, 30], [H.editedClaim, 52], [H.note, 34]]);
authorHeaders.forEach((h, i) => { author.getRange(`${col(i)}:${col(i)}`).format.columnWidth = authorWidths.get(h) ?? 18; });
if (rows.length) author.getRange(`A4:${authorInfo.last}${authorInfo.dataLastRow}`).format.rowHeight = 76;

setHeader(diagnostic, "\u81ea\u52a8\u8bca\u65ad\u8868\uff08v3.4\uff09- \u4f9b\u8ffd\u6eaf\uff0c\u65e5\u5e38\u4e0d\u9700\u4fee\u6539", col(diagnosticHeaders.length - 1));
const diagInfo = addTable(diagnostic, diagnosticHeaders, rows, "AutoDiagnosticsV34");
const diagWidths = new Map([[H.claimId, 10], [H.para, 10], [H.section, 24], [H.claim, 56], [H.type, 18], [H.domain, 28], [H.autoIntent, 30], [H.evidenceRoles, 36], [H.concepts, 42], [H.conceptSource, 34], ["precise query", 30], ["synonym query", 30], ["broad query", 30], ["retrieval terms", 38], [H.allowedBroad, 50], [H.suppressedBroad, 40], [H.suppressedHits, 34], [H.nextSuggestion, 42], [H.noReason, 40]]);
diagnosticHeaders.forEach((h, i) => { diagnostic.getRange(`${col(i)}:${col(i)}`).format.columnWidth = diagWidths.get(h) ?? 18; });
if (rows.length) diagnostic.getRange(`A4:${diagInfo.last}${diagInfo.dataLastRow}`).format.rowHeight = 70;

rules.getRange("A1:D1").merge();
rules.getRange("A1").values = [["v3.4 claim \u5ba1\u9605\u586b\u5199\u8bf4\u660e"]];
rules.getRange("A1:D1").format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 14 }, horizontalAlignment: "center" };
rules.getRange("A3:D12").values = [
  ["\u5b57\u6bb5", "\u9700\u8981\u505a\u4ec0\u4e48", "\u5efa\u8bae\u503c", "\u8bf4\u660e"],
  [H.action, "\u5224\u65ad\u8be5 claim \u662f\u5426\u4fdd\u7559\u3001\u4fee\u6539\u6216\u5220\u9664", "\u4fdd\u7559/\u5220\u9664/\u4fee\u6539/\u5408\u5e76/\u62c6\u5206/\u8865\u5145/\u6682\u7f13", "\u5982\u9700\u6539\u5199\uff0c\u5728\u201c\u4eba\u5de5\u4fee\u6539\u540e\u7684 claim\u201d\u586b\u5199\u3002"],
  [H.manualNeed, "\u786e\u8ba4\u662f\u5426\u8fdb\u5165 Stage B \u6587\u732e\u5339\u914d", "\u662f/\u5426/\u4ec5\u80cc\u666f\u5f15\u7528/\u6682\u4e0d\u786e\u5b9a", "\u53ea\u6709\u201c\u662f\u201d\u548c\u201c\u4ec5\u80cc\u666f\u5f15\u7528\u201d\u4f1a\u8fdb\u5165 Stage B\u3002"],
  [H.manualIntent, "\u81ea\u52a8\u5f15\u7528\u610f\u56fe\u4e0d\u51c6\u65f6\u518d\u9009", "\u53ef\u7559\u7a7a", "Stage B \u4f18\u5148\u4f7f\u7528\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe\u3002"],
  [H.editedClaim, "\u539f claim \u8fc7\u957f\u6216\u542b\u6df7\u5408\u5185\u5bb9\u65f6\u6539\u5199", "\u53ef\u7559\u7a7a", "Stage B \u4f18\u5148\u7528\u6b64\u5217\u5339\u914d\uff0c\u4fdd\u7559\u539f claim \u4f5c\u8ffd\u6eaf\u3002"],
  [H.evidenceRolesShort, "\u5feb\u901f\u770b\u8be5 claim \u9700\u8981\u4ec0\u4e48\u8bc1\u636e", "\u81ea\u52a8", "\u590d\u6742\u8bca\u65ad\u5b57\u6bb5\u5728 Sheet 2\uff0c\u4e0d\u5fc5\u65e5\u5e38\u4fee\u6539\u3002"],
  [H.noReason, "\u67e5\u770b\u672c\u7814\u7a76\u8bbe\u5b9a\u6216\u4e0d\u5b9c\u5f15\u7528\u98ce\u9669", "\u81ea\u52a8", "\u8868\u683c\u53c2\u6570\u3001\u6837\u54c1\u7f16\u53f7\u3001\u5177\u4f53\u5b9e\u9a8c\u6761\u4ef6\u7b49\u9700\u4eba\u5de5\u5224\u65ad\u3002"],
  ["Sheet 2", "\u8ffd\u6eaf\u81ea\u52a8\u68c0\u7d22\u6982\u5ff5\u548c domain gate", "\u4e0d\u9700\u5e38\u89c4\u4fee\u6539", "\u5305\u542b precise/synonym/broad query\u3001suppressed terms \u7b49\u3002"],
  ["Stage B", "\u7a0b\u5e8f\u81ea\u52a8\u6839\u636e Sheet 1 \u51b3\u7b56\u91cd\u7b97\u72b6\u6001", "\u4e0d\u9700\u201c\u540e\u7eed\u5339\u914d\u72b6\u6001\u201d\u5217", "\u65b0\u8868\u4e0d\u518d\u8ba9\u4f5c\u8005\u624b\u52a8\u7ef4\u62a4\u8be5\u5217\u3002"],
  ["\u5b89\u5168\u8fb9\u754c", "\u4e0d\u4fee\u6539\u539f DOCX \u6216 EndNote \u5b57\u6bb5", "\u53ea\u8bfb", "Stage 0/Stage A \u4e0d\u8bfb EndNote\u3001\u4e0d\u8bfb PDF\u3001\u4e0d\u63a8\u8350\u6587\u732e\u3002"],
];
rules.getRange("A3:D3").format = { fill: "#D9EAF7", font: { bold: true }, wrapText: true, horizontalAlignment: "center" };
rules.getRange("A3:D12").format = { wrapText: true, verticalAlignment: "top", borders: { preset: "all", style: "thin", color: "#CBD5E1" } };
[26, 45, 38, 66].forEach((width, i) => { rules.getRange(`${col(i)}:${col(i)}`).format.columnWidth = width; });
rules.getRange("A3:D12").format.rowHeight = 58;

const inspect = await workbook.inspect({ kind: "table", sheetId: "\u4f5c\u8005\u5ba1\u67e5\u8868", range: `A1:${col(authorHeaders.length - 1)}${Math.min(authorInfo.dataLastRow, 12)}`, include: "values,formulas", tableMaxRows: 12, tableMaxCols: Math.min(authorHeaders.length, 13), maxChars: 5000 });
await fs.writeFile(`${outputPath}.inspect.ndjson`, inspect.ndjson ?? "");
if (previewPath) {
  await fs.writeFile(`${previewPath}.skipped.txt`, "Preview rendering skipped; open the XLSX directly for review.\n", "utf8");
}
await fs.mkdir(path.dirname(outputPath), { recursive: true });
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await fs.writeFile(outputPath, xlsx.data ?? xlsx);
console.log(`[OK] Claim review workbook v3.4 created: ${outputPath}`);
