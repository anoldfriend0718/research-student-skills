param(
    [Parameter(Mandatory=$true)][string]$InputDocx,
    [Parameter(Mandatory=$true)][string]$OutputPdf,
    [Parameter(Mandatory=$true)][string]$AuditJson,
    [switch]$ReadOnly,
    [switch]$AuditParagraphs
)
$ErrorActionPreference = 'Stop'
$inputPath = (Resolve-Path -LiteralPath $InputDocx).Path
$pdfPath = [IO.Path]::GetFullPath($OutputPdf)
$auditPath = [IO.Path]::GetFullPath($AuditJson)
if ($inputPath -eq $pdfPath) { throw 'Input and output must differ.' }
foreach ($path in @($pdfPath,$auditPath)) {
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($path)) | Out-Null
}
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $doc = $word.Documents.Open($inputPath, $false, [bool]$ReadOnly, $false)
    if (-not $ReadOnly) { $doc.Fields.Update() | Out-Null }
    $doc.Repaginate()
    if (-not $ReadOnly) { $doc.Fields.Update() | Out-Null; $doc.Repaginate() }
    $doc.ExportAsFixedFormat($pdfPath, 17)
    $bookmarks = @()
    foreach ($bm in $doc.Bookmarks) {
        $r = $bm.Range.Duplicate
        $a = $r.Duplicate; $a.Collapse(1)
        $b = $r.Duplicate; $b.Collapse(0)
        $bookmarks += [ordered]@{name=$bm.Name;start=$r.Start;end=$r.End;page_start=$a.Information(3);page_end=$b.Information(3)}
    }
    $paragraphs = @()
    if ($AuditParagraphs) { foreach ($p in $doc.Paragraphs) {
        $r = $p.Range.Duplicate
        $a = $r.Duplicate; $a.Collapse(1)
        $b = $r.Duplicate
        if ($b.End -gt $b.Start) { $b.End = $b.End - 1 }
        $b.Collapse(0)
        $paragraphs += [ordered]@{start=$r.Start;end=$r.End;text=$r.Text.Trim();page_start=$a.Information(3);page_end=$b.Information(3);pictures=$r.InlineShapes.Count}
    } }
    $result = [ordered]@{input=$inputPath;pdf=$pdfPath;word_version=$word.Version;pages=$doc.ComputeStatistics(2);bookmarks=$bookmarks;paragraphs=$paragraphs}
    $result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $auditPath -Encoding utf8
    if (-not $ReadOnly) { $doc.Save() }
    Write-Output ("Word rendered {0} pages" -f $result.pages)
} finally {
    if ($null -ne $doc) { $doc.Close(0); [Runtime.InteropServices.Marshal]::FinalReleaseComObject($doc) | Out-Null }
    if ($null -ne $word) { $word.Quit(); [Runtime.InteropServices.Marshal]::FinalReleaseComObject($word) | Out-Null }
    [GC]::Collect(); [GC]::WaitForPendingFinalizers()
}
