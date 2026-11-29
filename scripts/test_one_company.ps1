<#
.SYNOPSIS
  Try one company through every mode before running a whole list.

.DESCRIPTION
  Writes a one-row input file for the company (templates\inputs format) and runs each mode on it.
  Default: dry runs only (no AI, no credits). With -Real: a real run of that one company
  (AI calls; company data capped at -MaxCredits Firecrawl credits), then the values workbook
  and the CDP workbook from it. Nothing is pushed to CDP.
  Ends with one line per mode: OK, CHECK (worked, but read the note) or FAIL.
  Files: output\test_one\<company_id>\  Runs: test-<company_id>-<mode>

.EXAMPLE
  .\scripts\test_one_company.ps1 -Name "Siemens AG" -Country DE
  .\scripts\test_one_company.ps1 -Name "Siemens AG" -Country DE -Lei W38RGI023J3WT1HWRP32 -Real
  .\scripts\test_one_company.ps1 -Name "Volvo AB" -Country SE -Modes pay,lti
  .\scripts\test_one_company.ps1 -List data\dach.xlsx -CompanyId siemens-ag-1a2b3c4d
    (one company of your own list, with its roles / fields columns as you filled them)
#>
[CmdletBinding()]
param(
    [string]$Name = "",
    [string]$Country = "",
    [string]$Lei = "",
    [string]$CompanyId = "",
    [string]$List = "",                   # your company list (CSV or Excel): test its row -CompanyId
    [ValidateSet("company", "pay", "lti", "sti")][string[]]$Modes = @("company", "pay", "lti", "sti"),
    [switch]$Real,
    [string]$Model = "",
    [int]$MaxCredits = 30
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Py = ".venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"
$env:REPORTS_MD_ONLY = "1"
$Roles = ""; $Fields = ""
if ($List) {
    if (-not $CompanyId) { throw "-List needs -CompanyId (the company_id of the row to test)" }
    $code = "import json,sys; from extractor.input_file import read_rows; " +
            "rows=[{k.strip().lower():v for k,v in r.items()} for r in read_rows(sys.argv[1])]; " +
            "r=next((r for r in rows if r.get('company_id')==sys.argv[2]),None); print(json.dumps(r))"
    $row = (& $Py -c $code $List $CompanyId) | ConvertFrom-Json
    if (-not $row) { throw "no row with company_id $CompanyId in $List" }
    $Name, $Country, $Lei = $row.company_name, $row.country, $row.lei
    $Roles = if ($row.roles) { $row.roles } elseif ($row.pay_roles) { $row.pay_roles } else { "" }
    $Fields = if ($row.fields) { $row.fields } elseif ($row.pay_fields) { $row.pay_fields } else { "" }
}
if (-not $Name -or $Country -notmatch "^[A-Za-z]{2}$") { throw "give -Name and -Country (2 letters), or -List with -CompanyId" }
$Country = $Country.ToUpper()
if (-not $CompanyId) {
    $CompanyId = (($Name.ToLower() -replace "[^a-z0-9]+", "-").Trim("-")) + "-" + $Country.ToLower()
}
$dir = "output\test_one\$CompanyId"
New-Item -ItemType Directory -Force $dir | Out-Null
$pay = "$dir\company_pay_lti_sti.csv"
$dp = "$dir\company_datapoints.csv"
"company_id,company_name,country,lei,roles,fields`n$CompanyId,`"$Name`",$Country,$Lei,`"$Roles`",`"$Fields`"" | Set-Content -Encoding utf8 $pay
"company_id,company_name,country,lei`n$CompanyId,`"$Name`",$Country,$Lei" | Set-Content -Encoding utf8 $dp
if ($Roles -or $Fields) { Write-Host "Pay targets from the list: roles '$Roles' fields '$Fields'" -ForegroundColor Yellow }
$results = [System.Collections.Generic.List[object]]::new()

function Py([string[]]$cmd) {
    Write-Host ">> python $($cmd -join ' ')" -ForegroundColor Cyan
    $out = & $Py @cmd 2>&1 | ForEach-Object { "$_" }
    $out | Select-Object -Last 4 | ForEach-Object { Write-Host "   $_" }
    return @{ code = $LASTEXITCODE; text = ($out -join "`n") }
}
function Add($mode, $result, $note) {
    $results.Add([pscustomobject]@{ Mode = $mode; Result = $result; Note = $note })
}
function DryStatus([string]$text) {
    # a dry run writes no summary: read "[1/1] <name>: <status> (<note>)" from what it printed
    $m = [regex]::Match($text, "(?m)^\[1/1\] .*?: (\S+)(?: \((.*)\))?\s*$")
    if (-not $m.Success) { return $null }
    return [pscustomobject]@{ status = $m.Groups[1].Value; note = $m.Groups[2].Value }
}
function Status($run, $kind) {
    $s = "output\$kind\$run\summary.csv"
    if (-not (Test-Path $s)) { return $null }
    return Import-Csv $s | Where-Object { $_.company_id -eq $CompanyId } | Select-Object -First 1
}

# 1. is the company's report on disk?
$r = Py (@("-m", "extractor.report_library", "-c", $Name, "-k", $Country) + $(if ($Lei) { @("-l", $Lei) } else { @() }))
if ($r.code -eq 0) { Add "reports on disk" "OK" (($r.text -split "`n" | Where-Object { $_ -match "^\[" }).Count.ToString() + " file(s)") }
else { Add "reports on disk" "CHECK" "no matching local report; affected modes are skipped for review" }

# 2. the modes
foreach ($m in $Modes) {
    switch ($m) {
        "company" {
            $c = @("-m", "extractor.datapoints", $dp, "--out", "$dir\datapoints.csv", "--no-dashboard", "--local-only")
            $d = Py ($c + @("--dry-run"))
            if ($d.code -ne 0) { Add "company (dry)" "FAIL" "exit $($d.code)"; break }
            Add "company (dry)" "OK" (($d.text -split "`n" | Where-Object { $_ -match "^Dry run" }) -join "")
            if ($Real) {
                $x = Py ($c + @("--redo", "--max-run-credits", "$MaxCredits"))
                $n = if (Test-Path "$dir\datapoints.csv") { (Import-Csv "$dir\datapoints.csv" | Where-Object { $_.value }).Count } else { 0 }
                Add "company (real)" $(if ($x.code -eq 0 -and $n -gt 0) { "OK" } else { "FAIL" }) "$n values found"
            }
        }
        { $_ -in "pay", "lti", "sti" } {
            $kind = if ($m -eq "pay") { "pay_roles" } else { $m }
            $mod = if ($m -eq "pay") { @("-m", "extractor.pay_roles", "--mode", "role", "--roles", "required") } else { @("-m", "extractor.$m") }
            $run = "test-$CompanyId-$m"
            $d = Py ($mod + @("--companies", $pay, "--run-id", "$run-dry", "--dry-run", "--md-only"))
            $st = DryStatus $d.text
            if ($d.code -ne 0) { Add "$m (dry)" "FAIL" "exit $($d.code)"; break }
            $annual = $m -eq "pay" -and $st -and $st.status -eq "no_local_report" -and $st.note -like "annual_only:*"
            Add "$m (dry)" $(if ($st -and $st.status -eq "dry_run") { "OK" } else { "CHECK" }) "$($st.status) $($st.note)".Trim()
            if ($annual) {
                $d2 = Py ($mod + @("--companies", $pay, "--run-id", "$run-annual-dry", "--source", "annual", "--dry-run", "--md-only"))
                $st2 = DryStatus $d2.text
                Add "pay from annual report (dry)" $(if ($st2 -and $st2.status -eq "dry_run") { "OK" } else { "FAIL" }) "$($st2.status)"
            }
            if ($Real) {
                $realArgs = @("--companies", $pay, "--run-id", $run, "--force", "--md-only")
                if ($annual) { $realArgs += @("--source", "annual") }
                if ($Model) { $realArgs += @("--model", $Model) }
                $x = Py ($mod + $realArgs)
                $st = Status $run $kind
                $ok = $st -and $st.status -like "ok*"
                $what = if ($m -eq "pay") { "$($st.lines) pay lines" } else { "$($st.plans) plans, $($st.errors) errors" }
                Add "$m (real)" $(if ($ok -and $st.status -eq "ok") { "OK" } elseif ($ok) { "CHECK" } else { "FAIL" }) "$($st.status) $what $($st.note)".Trim()
            }
        }
    }
}

# 3. with a real pay run: the values workbook and the CDP workbook (nothing pushed)
if ($Real -and $Modes -contains "pay" -and (Test-Path "output\pay_roles\test-$CompanyId-pay\companies")) {
    $dpArg = if (Test-Path "$dir\datapoints.csv") { @("--datapoints", "$dir\datapoints.csv") } else { @() }
    $x = Py (@("-m", "extractor.cdp_excel", "--pay-run", "test-$CompanyId-pay", "--out", "$dir\CDP_data_test.xlsx") + $dpArg)
    $line = ($x.text -split "`n" | Where-Object { $_ -match "^Pay:" }) -join ""
    Add "values + CDP workbook" $(if ($x.code -eq 0) { "OK" } else { "FAIL" }) "$line -> $dir"
}

$review = Py @("-m", "extractor.run_review", "--combine", "output")
if ($review.code -eq 0) { Write-Host "Combined review: output\not_run_review.xlsx" }

Write-Host ""
Write-Host "== $Name ($Country)  id $CompanyId  $(if ($Real) { 'REAL' } else { 'dry runs only' })" -ForegroundColor Yellow
$results | Format-Table -AutoSize -Wrap
if ($results | Where-Object Result -eq "FAIL") { exit 1 }
