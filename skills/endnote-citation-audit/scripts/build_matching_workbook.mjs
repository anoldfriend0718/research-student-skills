#!/usr/bin/env node
import fs from "node:fs/promises";
import path from "node:path";
import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

function arg(name) {
  const index = process.argv.indexOf(name);
  if (index < 0 || !process.argv[index + 1]) throw new Error(`Missing ${name}`);
  return process.argv[index + 1];
}
function optionalArg(name, fallback = null) {
  const index = process.argv.indexOf(name);
  return index >= 0 && process.argv[index + 1] ? process.argv[index + 1] : fallback;
}
function col(index) {
  let output = "";
  let number = index + 1;
  while (number) {
    const remainder = (number - 1) % 26;
    output = String.fromCharCode(65 + remainder) + output;
    number = Math.floor((number - 1) / 26);
  }
  return output;
}
function asText(value) {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value) || typeof value === "object") return JSON.stringify(value);
  return value;
}

const inputPath = path.resolve(arg("--input"));
const auditPath = path.resolve(arg("--audit"));
const outputPath = path.resolve(arg("--output"));
const previewPath = optionalArg("--preview");
const rows = JSON.parse(await fs.readFile(inputPath, "utf8"));
const audit = JSON.parse(await fs.readFile(auditPath, "utf8"));
if (!Array.isArray(rows)) throw new Error("--input must be an array of citation-matching rows.");

const H = {
  status: "\u5ba1\u6838\u72b6\u6001",
  claimText: "claim \u539f\u6587",
  claimCore: "claim \u6838\u5fc3\u53e5",
  claimType: "claim \u7c7b\u578b",
  intent: "\u5f15\u7528\u610f\u56fe",
  concepts: "\u68c0\u7d22\u6982\u5ff5",
  rank: "\u63a8\u8350\u5e8f",
  recNo: "EndNote \u8bb0\u5f55\u53f7",
  reference: "\u63a8\u8350\u6587\u732e",
  journal: "\u671f\u520a",
  year: "\u5e74\u4efd",
  pdfPath: "PDF \u8def\u5f84",
  passagePage: "top passage \u9875\u7801",
  passageText: "top passage \u6587\u672c",
  passageSection: "passage \u6240\u5c5e\u90e8\u5206",
  autoGrade: "\u81ea\u52a8\u652f\u6301\u7b49\u7ea7",
  reason: "\u652f\u6301\u7406\u7531",
  risk: "\u4e0d\u5339\u914d\u98ce\u9669",
  metaHits: "\u5143\u6570\u636e\u547d\u4e2d\u8bcd",
  score: "\u5339\u914d\u5206\u6570",
  check: "\u4eba\u5de5\u6838\u67e5\u8981\u70b9",
  manualGrade: "\u4eba\u5de5\u786e\u8ba4\u7b49\u7ea7",
  insertPosition: "\u5efa\u8bae\u63d2\u5165\u4f4d\u7f6e",
  supplement: "\u662f\u5426\u5efa\u8bae\u8865\u5145\u65b0\u6587\u732e",
};
const reviewGateHeaders = [
  "claim \u6765\u6e90", "claim \u5ba1\u9605\u72b6\u6001", "\u4eba\u5de5\u786e\u8ba4\u662f\u5426\u9700\u8981\u5f15\u7528", "\u8df3\u8fc7\u539f\u56e0", "\u539f\u59cb claim", "\u5339\u914d\u7528 claim",
];
const roleHeaders = [
  "\u81ea\u52a8\u5f15\u7528\u610f\u56fe", "\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe", "\u8bc1\u636e\u89d2\u8272\u9700\u6c42",
  "\u5019\u9009\u6587\u732e\u89d2\u8272\u547d\u4e2d", "\u7f3a\u5931\u8bc1\u636e\u89d2\u8272", "\u89d2\u8272\u5b9a\u5411\u9605\u8bfb\u662f\u5426\u5b8c\u6210",
  "\u76ee\u6807\u8bc1\u636e\u89d2\u8272", "\u6bcf\u4e2a\u8bc1\u636e\u89d2\u8272\u7684\u547d\u4e2d\u60c5\u51b5", "\u6bcf\u4e2a\u8bc1\u636e\u89d2\u8272\u5bf9\u5e94\u7684 top passage",
  "\u56e0\u89d2\u8272\u7f3a\u5931\u5bfc\u81f4\u7684\u964d\u7ea7\u539f\u56e0", "\u662f\u5426\u53ea\u662f\u4e3b\u9898\u76f8\u5173", "\u662f\u5426\u7ec4\u4ef6\u7ea7\u8bc1\u636e",
  "\u662f\u5426\u6a21\u578b\u7ed3\u6784\u8bc1\u636e", "\u662f\u5426\u5c3a\u5ea6/\u5de5\u4f5c\u6d41\u8bc1\u636e", "\u662f\u5426\u53c2\u6570/\u7269\u6027\u8bc1\u636e",
  "\u4e8c\u6b21\u5224\u7ea7\u662f\u5426\u7531\u89d2\u8272\u8bc1\u636e\u51b3\u5b9a", "\u964d\u7ea7\u539f\u56e0",
];
const semanticHeaders = [
  "\u662f\u5426\u5b8c\u6210\u8bed\u4e49\u9605\u8bfb", "\u8bed\u4e49\u9605\u8bfb\u7248\u672c", "\u8bed\u4e49\u9605\u8bfb\u6458\u8981", "\u7814\u7a76\u5bf9\u8c61\u4e00\u81f4\u6027", "\u673a\u5236\u65b9\u5411\u4e00\u81f4\u6027", "\u5c3a\u5ea6/\u5de5\u51b5\u4e00\u81f4\u6027", "\u5b9a\u91cf\u503c\u652f\u6301\u60c5\u51b5", "\u8bed\u4e49\u4e0d\u5339\u914d\u98ce\u9669", "\u4e8c\u6b21\u5224\u7ea7\u7ed3\u679c", "\u4e8c\u6b21\u5224\u7ea7\u7406\u7531", "semantic assessment cache key",
];
const preferredHeaders = [
  H.status, "claim ID", ...reviewGateHeaders, H.claimText, H.claimCore, H.claimType, H.intent, ...roleHeaders.slice(0, 3), H.concepts,
  "phenomenon", "entity", "relationship", "context", "boundary", "precise query", "synonym query", "broad query",
  H.rank, H.recNo, "DOI", H.reference, H.journal, H.year, H.pdfPath, H.passagePage, H.passageText,
  H.passageSection, H.autoGrade, H.reason, H.risk, H.metaHits, H.score, ...roleHeaders.slice(3), ...semanticHeaders, H.check, H.manualGrade,
  H.insertPosition, H.supplement,
];
const extraHeaders = rows.length ? Object.keys(rows[0]).filter((h) => !preferredHeaders.includes(h)) : [];
const headers = [...preferredHeaders, ...extraHeaders];
const matrix = rows.map((row) => headers.map((header) => asText(row[header])));
const last = col(headers.length - 1);
const dataLastRow = matrix.length + 3;
const workbook = Workbook.create();
const summary = workbook.worksheets.add("\u6838\u67e5\u6458\u8981");
const matching = workbook.worksheets.add("\u5f15\u7528\u5339\u914d\u8868");
const claims = workbook.worksheets.add("claim\u6e05\u5355");
const rules = workbook.worksheets.add("\u5224\u5b9a\u89c4\u5219");
for (const sheet of [summary, matching, claims, rules]) sheet.showGridLines = false;

summary.getRange("A1:F1").merge();
summary.getRange("A1").values = [["EndNote \u5f15\u7528\u6838\u67e5 v3.3 \u6458\u8981\uff08\u5f15\u7528\u610f\u56fe/\u8bc1\u636e\u89d2\u8272\u5339\u914d\uff09"]];
summary.getRange("A1:F1").format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 16 }, horizontalAlignment: "center", verticalAlignment: "center" };
summary.getRange("A3:B20").values = [
  ["\u751f\u6210\u65f6\u95f4\u0028UTC\u0029", audit.generated_at_utc ?? ""],
  ["EndNote \u89e3\u6790\u8bb0\u5f55\u6570", audit.counts?.parsed_records ?? 0],
  ["EndNote \u53bb\u91cd\u8bb0\u5f55\u6570", audit.counts?.unique_records ?? 0],
  ["PDF \u6587\u4ef6\u6570", audit.counts?.pdf_files ?? 0],
  ["\u5b9a\u4f4d PDF \u8bb0\u5f55\u6570", audit.counts?.pdf_records_located ?? 0],
  ["\u5df2\u5efa\u7acb passage \u7684 PDF \u8bb0\u5f55\u6570", audit.counts?.pdf_records_indexed_with_passages ?? 0],
  ["PDF passages", audit.counts?.pdf_passages ?? 0],
  ["claim \u6570", audit.counts?.claims ?? 0],
  ["\u5019\u9009\u5339\u914d\u884c\u6570", audit.counts?.candidate_rows ?? 0],
  ["\u8fd4\u56de top passages \u6570", audit.counts?.top_passages_returned ?? 0],
  ["\u5185\u90e8\u6570\u636e/\u4e0d\u5efa\u8bae\u5916\u90e8\u5f15\u7528 claim", audit.counts?.internal_or_no_external_claims ?? 0],
  ["\u9636\u6bb5A\u5ba1\u9605\u884c/\u8df3\u8fc7 claim", `${audit.counts?.claim_review_rows ?? 0} / ${audit.counts?.skipped_claims ?? 0}`],
  ["\u5b8c\u6210\u8bed\u4e49\u9605\u8bfb\u6587\u732e/claim-paper", `${audit.counts?.completed_semantic_unique_records ?? 0} / ${audit.counts?.claim_paper_assessments ?? 0}`],
  ["\u8bed\u4e49\u7f13\u5b58\u547d\u4e2d\uff08paper/assessment\uff09", `${audit.counts?.paper_reading_cache_hits ?? 0} / ${audit.counts?.claim_paper_assessment_hits ?? 0}`],
  ["SQLite \u7f13\u5b58", `${audit.pdf_index?.index_db ?? ""}`],
  ["\u672c\u6b21\u66f4\u65b0/\u8df3\u8fc7", `${audit.pdf_index?.records_updated ?? 0} / ${audit.pdf_index?.records_skipped_unchanged ?? 0}`],
  ["\u53ea\u8bfb\u4fdd\u8bc1", audit.readonly_guarantee ?? ""],
  ["\u8b66\u544a", (audit.warnings ?? []).join("\n")],
];
summary.getRange("A3:A20").format = { fill: "#E8EEF5", font: { bold: true }, wrapText: true, verticalAlignment: "center" };
summary.getRange("A3:B20").format.borders = { preset: "all", style: "thin", color: "#CBD5E1" };
summary.getRange("B3:B20").format.wrapText = true;
summary.getRange("A19:B21").values = [
  ["\u7ae0\u8282 DOCX", `${audit.source_files?.chapter?.path ?? ""}\n${audit.source_files?.chapter?.sha256 ?? ""}`],
  ["EndNote XML/RIS", `${audit.source_files?.endnote_export?.path ?? ""}\n${audit.source_files?.endnote_export?.sha256 ?? ""}`],
  ["PDF \u76ee\u5f55", audit.source_files?.pdf_dir ?? ""],
];
summary.getRange("A19:A21").format = { fill: "#E8EEF5", font: { bold: true }, wrapText: true };
summary.getRange("A19:B21").format.borders = { preset: "all", style: "thin", color: "#CBD5E1" };
summary.getRange("B19:B21").format.wrapText = true;
summary.getRange("A:A").format.columnWidth = 28;
summary.getRange("B:B").format.columnWidth = 92;
summary.getRange("A1:F1").format.rowHeight = 30;
summary.getRange("A3:B20").format.rowHeight = 32;
summary.getRange("A19:B21").format.rowHeight = 48;

matching.getRange(`A1:${last}1`).merge();
matching.getRange("A1").values = [["\u5f15\u7528\u5339\u914d\u8868 v3.2 - \u4ec5\u5339\u914d\u9636\u6bb5A\u4eba\u5de5\u786e\u8ba4\u7684 claim\uff0c\u4e8c\u6b21\u5224\u7ea7\u9700\u4eba\u5de5\u786e\u8ba4"]];
matching.getRange(`A1:${last}1`).format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 14 }, horizontalAlignment: "center", verticalAlignment: "center" };
matching.getRange(`A3:${last}3`).values = [headers];
matching.getRange(`A3:${last}3`).format = { fill: "#D9EAF7", font: { bold: true, color: "#17365D" }, horizontalAlignment: "center", verticalAlignment: "center", wrapText: true };
if (matrix.length) {
  matching.getRange(`A4:${last}${dataLastRow}`).values = matrix;
  const region = matching.getRange(`A3:${last}${dataLastRow}`);
  region.format.borders = { preset: "all", style: "thin", color: "#D5DCE5" };
  region.format.wrapText = true;
  region.format.verticalAlignment = "top";
  matching.tables.add(`A3:${last}${dataLastRow}`, true, "CitationMatchingTableV33");
  const statusIdx = headers.indexOf(H.status);
  const manualIdx = headers.indexOf(H.manualGrade);
  const autoIdx = headers.indexOf(H.autoGrade);
  if (statusIdx >= 0) matching.getRange(`${col(statusIdx)}4:${col(statusIdx)}${dataLastRow}`).dataValidation = { rule: { type: "list", values: ["\u5f85\u786e\u8ba4", "\u901a\u8fc7", "\u4fee\u6539", "\u4e0d\u91c7\u7528"] } };
  if (manualIdx >= 0) matching.getRange(`${col(manualIdx)}4:${col(manualIdx)}${dataLastRow}`).dataValidation = { rule: { type: "list", values: ["\u5f85\u786e\u8ba4", "\u5f3a\u652f\u6301", "\u90e8\u5206\u652f\u6301", "\u80cc\u666f\u652f\u6301", "\u4e0d\u652f\u6301/\u4e0d\u5339\u914d", "\u4ec5\u5143\u6570\u636e\u5019\u9009"] } };
  if (autoIdx >= 0) {
    const autoRange = matching.getRange(`${col(autoIdx)}4:${col(autoIdx)}${dataLastRow}`);
    autoRange.conditionalFormats.add("containsText", { text: "\u5f3a\u652f\u6301", format: { fill: "#C6E0B4", font: { color: "#385723" } } });
    autoRange.conditionalFormats.add("containsText", { text: "\u90e8\u5206\u652f\u6301", format: { fill: "#DDEBF7", font: { color: "#1F4E78" } } });
    autoRange.conditionalFormats.add("containsText", { text: "\u80cc\u666f\u652f\u6301", format: { fill: "#FFF2CC", font: { color: "#7A5A00" } } });
    autoRange.conditionalFormats.add("containsText", { text: "\u4e0d\u652f\u6301", format: { fill: "#FCE4D6", font: { color: "#9C0006" } } });
    autoRange.conditionalFormats.add("containsText", { text: "\u4ec5\u5143\u6570\u636e", format: { fill: "#E7E6E6", font: { color: "#525252" } } });
  }
}
matching.freezePanes.freezeRows(3);
const widths = new Map([
  [H.status, 12], ["claim ID", 10], [H.claimText, 46], [H.claimCore, 42], [H.claimType, 18], [H.intent, 30], ["\u81ea\u52a8\u5f15\u7528\u610f\u56fe", 30], ["\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe", 30], ["\u8bc1\u636e\u89d2\u8272\u9700\u6c42", 42], [H.concepts, 38],
  [H.reference, 58], [H.pdfPath, 42], [H.passagePage, 16], [H.passageText, 78], [H.passageSection, 18], [H.autoGrade, 24],
  [H.reason, 44], [H.risk, 46], ["\u5019\u9009\u6587\u732e\u89d2\u8272\u547d\u4e2d", 46], ["\u7f3a\u5931\u8bc1\u636e\u89d2\u8272", 36], ["\u6bcf\u4e2a\u8bc1\u636e\u89d2\u8272\u5bf9\u5e94\u7684 top passage", 68], ["\u56e0\u89d2\u8272\u7f3a\u5931\u5bfc\u81f4\u7684\u964d\u7ea7\u539f\u56e0", 44], ["\u964d\u7ea7\u539f\u56e0", 44], ["\u8bed\u4e49\u9605\u8bfb\u6458\u8981", 60], ["\u8bed\u4e49\u4e0d\u5339\u914d\u98ce\u9669", 44], ["\u4e8c\u6b21\u5224\u7ea7\u7406\u7531", 44], ["\u539f\u59cb claim", 50], ["\u5339\u914d\u7528 claim", 50], [H.check, 44], [H.insertPosition, 42], [H.supplement, 26], [H.score, 12],
]);
headers.forEach((h, i) => { matching.getRange(`${col(i)}:${col(i)}`).format.columnWidth = widths.get(h) ?? 18; });
matching.getRange("A1:A3").format.rowHeight = 28;
if (matrix.length) matching.getRange(`A4:${last}${dataLastRow}`).format.rowHeight = 76;

const claimRows = (audit.claims ?? []).map((c) => [c.claim_id, c.section, c.claim_type, c.citation_intent, c.auto_citation_intent ?? "", c.manual_citation_intent ?? "", c.evidence_role_needs ?? "", c.claim_core, c.needs_external_citation ? "\u662f" : "\u5426", c.internal_data_warning ?? "", (c.concepts?.all_terms ?? []).join("; ")]);
claims.getRange("A1:K1").values = [["claim ID", "\u7ae0\u8282\u4f4d\u7f6e", "claim \u7c7b\u578b", "\u5f15\u7528\u610f\u56fe", "\u81ea\u52a8\u5f15\u7528\u610f\u56fe", "\u4eba\u5de5\u786e\u8ba4\u5f15\u7528\u610f\u56fe", "\u8bc1\u636e\u89d2\u8272\u9700\u6c42", "claim \u6838\u5fc3\u53e5", "\u662f\u5426\u5efa\u8bae\u5916\u90e8\u5f15\u7528", "\u5185\u90e8\u6570\u636e\u63d0\u793a", "\u68c0\u7d22\u6982\u5ff5"]];
if (claimRows.length) {
  claims.getRange(`A2:K${claimRows.length + 1}`).values = claimRows;
  claims.getRange(`A1:K${claimRows.length + 1}`).format = { wrapText: true, verticalAlignment: "top", borders: { preset: "all", style: "thin", color: "#CBD5E1" } };
  claims.tables.add(`A1:K${claimRows.length + 1}`, true, "ClaimTableV33");
}
[10, 24, 20, 30, 30, 30, 42, 64, 20, 46, 56].forEach((width, i) => { claims.getRange(`${col(i)}:${col(i)}`).format.columnWidth = width; });
claims.freezePanes.freezeRows(1);

rules.getRange("A1:D1").merge();
rules.getRange("A1").values = [["v3.3 \u5f15\u7528\u610f\u56fe/\u8bc1\u636e\u89d2\u8272\u5224\u5b9a\u89c4\u5219"]];
rules.getRange("A1:D1").format = { fill: "#17365D", font: { bold: true, color: "#FFFFFF", size: 14 }, horizontalAlignment: "center" };
rules.getRange("A3:D8").values = [
  ["\u652f\u6301\u7b49\u7ea7", "\u542b\u4e49", "\u9ed8\u8ba4\u5904\u7406", "\u4eba\u5de5\u6838\u67e5\u8981\u70b9"],
  ["\u5f3a\u652f\u6301", "passage \u76f4\u63a5\u8986\u76d6 claim \u6240\u9700\u7684\u5173\u952e\u8bc1\u636e\u89d2\u8272\u3001\u5bf9\u8c61\u548c\u8fb9\u754c\u6761\u4ef6", "\u4ecd\u9700\u4eba\u5de5\u786e\u8ba4", "\u68c0\u67e5\u5bf9\u8c61\u3001\u5de5\u51b5\u3001\u5355\u4f4d\u548c\u7ed3\u8bba\u65b9\u5411"],
  ["\u90e8\u5206\u652f\u6301", "\u652f\u6301 claim \u7684\u4e00\u90e8\u5206\uff0c\u6216\u6761\u4ef6/\u5c3a\u5ea6\u8f83\u63a5\u8fd1", "\u4ecd\u9700\u4eba\u5de5\u786e\u8ba4", "\u6807\u51fa\u672a\u8986\u76d6\u7684\u9650\u5b9a\u6761\u4ef6"],
  ["\u80cc\u666f\u652f\u6301", "\u53ea\u652f\u6301\u9886\u57df\u80cc\u666f\uff0c\u4e0d\u652f\u6301\u5177\u4f53\u7ed3\u8bba", "\u4e0d\u76f4\u63a5\u63d2\u5165\u7ed3\u8bba\u53e5", "\u8c03\u6574\u5230\u80cc\u666f\u53e5\u6216\u8865\u5145\u6587\u732e"],
  ["\u4e0d\u652f\u6301/\u4e0d\u5339\u914d", "\u4e3b\u9898\u76f8\u5173\u4f46\u5bf9\u8c61\u3001\u5c3a\u5ea6\u3001\u673a\u5236\u6216\u5de5\u51b5\u4e0d\u4e00\u81f4", "\u4e0d\u63d2\u5165", "\u4e0d\u8981\u88ab\u9898\u540d\u76f8\u5173\u8bef\u5bfc"],
  ["\u4ec5\u5143\u6570\u636e\u5019\u9009", "\u9898\u540d/\u6458\u8981\u76f8\u5173\uff0c\u672a\u5b9a\u4f4d PDF \u6b63\u6587\u8bc1\u636e", "\u4e0d\u81ea\u52a8\u63d2\u5165", "\u9700\u6253\u5f00 PDF \u6216\u8865\u5145\u6587\u732e"],
];
rules.getRange("A3:D3").format = { fill: "#D9EAF7", font: { bold: true }, wrapText: true, horizontalAlignment: "center" };
rules.getRange("A3:D8").format = { wrapText: true, verticalAlignment: "top", borders: { preset: "all", style: "thin", color: "#CBD5E1" } };
[24, 58, 22, 58].forEach((width, i) => { rules.getRange(`${col(i)}:${col(i)}`).format.columnWidth = width; });
rules.getRange("A3:D8").format.rowHeight = 54;

const inspect = await workbook.inspect({ kind: "table", sheetId: "\u5f15\u7528\u5339\u914d\u8868", range: `A1:${last}${Math.min(dataLastRow, 12)}`, include: "values,formulas", tableMaxRows: 12, tableMaxCols: Math.min(headers.length, 12), maxChars: 5000 });
await fs.writeFile(`${outputPath}.inspect.ndjson`, inspect.ndjson ?? "");
if (previewPath) {
  const note = "Preview rendering is unavailable in this exporter. Open the XLSX directly for review.\n";
  await fs.writeFile(`${previewPath}.skipped.txt`, note, "utf8");
}
await fs.mkdir(path.dirname(outputPath), { recursive: true });
const xlsx = await SpreadsheetFile.exportXlsx(workbook);
await xlsx.save(outputPath);
console.log(`[OK] Workbook created: ${outputPath}`);
process.exit(0);
