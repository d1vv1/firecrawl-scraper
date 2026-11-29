<#
.SYNOPSIS
  The FY2025 extraction, one step at a time (docs/run_commands.md says when to run each).

.DESCRIPTION
  Every step prints the command it runs, then runs it. Steps ending in -dry ask no AI and spend
  no credits: run them first on every new company list. Nothing here writes to CDP: the push
  steps are dry runs, and the --apply command they print is yours to run after review.

  Run ids are made from -Region, so the steps of one region find each other:
    <region>-role, <region>-role-gapfill, <region>-annual, <region>-annual-gapfill,
    <region>-lti, <region>-sti, output\<region>_datapoints.csv

.EXAMPLE
  .\scripts\run_fy2025.ps1 pay-dry -Region dach -Companies data\dach.csv
  .\scripts\run_fy2025.ps1 pay-run -Region dach -Companies data\dach.csv
  .\scripts\run_fy2025.ps1 cdp-excel -PayRun dach-role-gapfill,dach-annual-gapfill -Fx data\fx_rates.csv
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position = 0)]
    [ValidateSet("setup", "tests",
                 "company-dry", "company-run", "company-ownership", "company-checks", "company-combine", "company-gaps",
                 "pay-dry", "pay-run", "pay-annual-dry", "pay-annual", "pay-gapfill", "pay-fix", "pay-remap", "pay-score",
                 "lti-dry", "lti-run", "sti-dry", "sti-run",
                 "values", "ranges", "cdp-excel", "push-companies-dry", "push-pay-dry")]
    [string]$Step,
    [string]$Region = "",                 # short name used in run ids: uk, se, dach, nordics, benelux
    [string]$Companies = "",              # the input list (templates\inputs\)
    [string]$Countries = "",              # optional filter, e.g. DE,AT,CH
    [string]$Only = "",                   # optional company_ids, comma-separated
    [int]$Limit = 0,                      # optional: the first N companies only (try a few first)
    [int]$Workers = 3,
    [string]$Model = "",                  # e.g. google/gemini-2.5-pro for the "with Pro" run
    [string[]]$PayRun = @(),              # final steps: the pay runs to use, later wins
    [string]$Combined = "output\fy2025_runs_datapoints.csv",
    [string[]]$NamesFrom = @(),           # earlier CDP_data.xlsx files (CDP's company names)
    [string[]]$Reference = @(),           # ranges: CDP_data workbooks already pushed (the reference pay)
    [string]$Fx = "",                     # currency_code,year,rate_to_usd
    [string]$Golden = "",                 # golden_pay_roles.csv
    [string]$Ranges = "",                 # ranges.json
    [string]$CdpFile = "",                # the CDP_data_<date>.xlsx to push
    [string]$Project = "allshares-data-ingest",
    [string]$Dataset = "compensation_data_prod",
    [string]$UploadedBy = "",
    [switch]$RetryFailed                  # pay-run, lti-run, sti-run: ask again the companies that failed
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Py = ".venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

function Need([string]$name, [string]$value) {
    if (-not $value) { throw "Step '$Step' needs -$name" }
}
function Run([string[]]$cmd) {
    Write-Host ">> python $($cmd -join ' ')" -ForegroundColor Cyan
    & $Py @cmd
    if ($LASTEXITCODE -ne 0) { throw "failed (exit $LASTEXITCODE): python $($cmd -join ' ')" }
    if ($cmd -contains "extractor.datapoints" -or $cmd -contains "extractor.pay_roles" -or
        $cmd -contains "extractor.lti" -or $cmd -contains "extractor.sti") {
        & $Py -m extractor.run_review --combine output
        if ($LASTEXITCODE -ne 0) { throw "failed to combine not-run review files" }
    }
}
function Filters {
    $f = @()
    if ($Countries) { $f += @("--countries", $Countries) }
    if ($Only) { $f += @("--only", $Only) }
    if ($Limit) { $f += @("--limit", "$Limit") }
    return $f
}
function Retry { if ($RetryFailed) { @("--retry-failed") } else { @() } }
function PayList { if ($Companies) { @("--companies", $Companies) } else { @() } }
function ModelArg { if ($Model) { @("--model", $Model) } else { @() } }
function AnnualOnly([string]$run) {
    # companies of a role run with no remuneration report but an annual report on disk
    $s = "output\pay_roles\$run\summary.csv"
    if (-not (Test-Path $s)) { throw "no ${s}: run pay-run first" }
    $ids = Import-Csv $s | Where-Object { $_.status -eq "no_local_report" -and $_.note -like "annual_only:*" } |
           ForEach-Object { $_.company_id }
    return ($ids -join ",")
}

switch ($Step) {
    # ---------------------------------------------------------------- once
    "setup" {
        & $Py -m pip install -r requirements.txt -r cdp_push\requirements.txt
        Write-Host "Check .env: LOCAL_REPORTS_DIR, VERTEX_MODEL / LLM_MODEL_*, REF_ROLES_XLSX, LEGAL_SOURCE_RULES"
        Write-Host "For the push: gcloud auth application-default login"
    }
    "tests" { Run @("-m", "pytest", "tests", "-q", "--ignore=tests/test_live.py") }

    # ---------------------------------------------------------------- company data (datapoints)
    "company-dry" {
        Need "Companies" $Companies; Need "Region" $Region
        Run (@("-m", "extractor.datapoints", $Companies, "--out", "output\${Region}_datapoints.csv", "--fields", "company", "--local-only", "--dry-run") + (Filters))
    }
    "company-run" {
        Need "Companies" $Companies; Need "Region" $Region
        Run (@("-m", "extractor.datapoints", $Companies, "--out", "output\${Region}_datapoints.csv",
               "--workers", "$Workers", "--fields", "company", "--local-only") + (Filters))
    }
    "company-ownership" {
        Need "Companies" $Companies; Need "Region" $Region
        Run (@("-m", "extractor.datapoints", $Companies, "--out", "output\${Region}_own_datapoints.csv",
               "--workers", "$Workers", "--fields", "ownership", "--local-only") + (Filters))
    }
    "company-checks" {
        Need "Region" $Region
        $csv = "output\${Region}_datapoints.csv"
        $c = @("-m", "extractor.output_checks", $csv); if ($Ranges) { $c += @("--ranges", $Ranges) }
        Run $c
        Run @("-m", "extractor.spot_check", $csv, "--share", "0.1")
    }
    "company-combine" {
        Need "Region" $Region
        $runs = @("output\${Region}_datapoints.csv")
        if (Test-Path "output\${Region}_own_datapoints.csv") { $runs += "output\${Region}_own_datapoints.csv" }
        Run (@("-m", "extractor.combine") + $runs + @("--into", $Combined))
    }
    "company-gaps" {
        Need "Region" $Region
        Run @("-m", "extractor.rerun_list", $Region, "--company-gaps", $Combined, "--out", "data\rerun_${Region}.csv")
        Write-Host "Then: company-run -Companies data\rerun_${Region}.csv"
    }

    # ---------------------------------------------------------------- pay (pay_roles)
    "pay-dry" {
        Need "Region" $Region
        Run (@("-m", "extractor.pay_roles", "--mode", "role", "--roles", "required", "--run-id", "$Region-role",
               "--dry-run", "--md-only") + (PayList) + (Filters))
    }
    "pay-run" {
        Need "Region" $Region
        Run (@("-m", "extractor.pay_roles", "--mode", "role", "--roles", "required", "--run-id", "$Region-role",
               "--workers", "$Workers", "--md-only") + (PayList) + (Filters) + (ModelArg) + (Retry))
    }
    "pay-annual-dry" {
        Need "Region" $Region
        $ids = AnnualOnly "$Region-role"
        if (-not $ids) { Write-Host "No company of $Region-role needs the annual report."; break }
        Run (@("-m", "extractor.pay_roles", "--mode", "role", "--roles", "required", "--source", "annual",
               "--run-id", "$Region-annual", "--only", $ids, "--dry-run", "--md-only") + (PayList))
    }
    "pay-annual" {
        Need "Region" $Region
        $ids = AnnualOnly "$Region-role"
        if (-not $ids) { Write-Host "No company of $Region-role needs the annual report."; break }
        Run (@("-m", "extractor.pay_roles", "--mode", "role", "--roles", "required", "--source", "annual",
               "--run-id", "$Region-annual", "--only", $ids, "--workers", "$Workers", "--md-only") + (PayList) + (ModelArg))
    }
    "pay-gapfill" {
        Need "Region" $Region
        foreach ($r in @("$Region-role", "$Region-annual")) {
            if (Test-Path "output\pay_roles\$r") {
                Run @("-m", "extractor.pay_roles", "--mode", "gapfill", "--from-run", $r, "--run-id", "$r-gapfill",
                      "--workers", "$Workers", "--md-only")
            }
        }
    }
    "pay-fix" {
        # free passes on finished runs: scale, quotes, Camelot's tables (no AI)
        Need "Region" $Region
        foreach ($r in @("$Region-role-gapfill", "$Region-annual-gapfill")) {
            if (Test-Path "output\pay_roles\$r") {
                Run @("-m", "extractor.pay_roles", "--fix-scale", $r, "--md-only")
                Run @("-m", "extractor.pay_roles", "--recheck", $r, "--md-only")
                Run @("-m", "extractor.pay_roles", "--table-check", $r, "--md-only")
            }
        }
    }
    "pay-remap" {
        # after ref_roles.xlsx changed (approved AI suggestions, new titles)
        Need "Region" $Region
        foreach ($r in @("$Region-role-gapfill", "$Region-annual-gapfill")) {
            if (Test-Path "output\pay_roles\$r") { Run @("-m", "extractor.pay_roles", "--remap", $r, "--md-only") }
        }
    }
    "pay-score" {
        Need "Region" $Region; Need "Golden" $Golden
        Run @("-m", "extractor.pay_roles_score", "--run", "$Region-role-gapfill", "--golden", $Golden)
    }

    # ---------------------------------------------------------------- LTI and STI
    "lti-dry" { Need "Region" $Region; Run (@("-m", "extractor.lti", "--run-id", "$Region-lti", "--dry-run", "--md-only") + (PayList) + (Filters)) }
    "lti-run" { Need "Region" $Region; Run (@("-m", "extractor.lti", "--run-id", "$Region-lti", "--workers", "$Workers", "--md-only") + (PayList) + (Filters) + (Retry)) }
    "sti-dry" { Need "Region" $Region; Run (@("-m", "extractor.sti", "--run-id", "$Region-sti", "--dry-run", "--md-only") + (PayList) + (Filters)) }
    "sti-run" { Need "Region" $Region; Run (@("-m", "extractor.sti", "--run-id", "$Region-sti", "--workers", "$Workers", "--md-only") + (PayList) + (Filters) + (Retry)) }

    # ---------------------------------------------------------------- last: CDP
    "values" {
        if (-not $PayRun) { throw "Step 'values' needs -PayRun" }
        $c = @("-m", "extractor.pay_values") + ($PayRun | ForEach-Object { @("--pay-run", $_) })
        if ($Reference) { Need "Fx" $Fx; $c += @("--fx", $Fx) + ($Reference | ForEach-Object { @("--reference", $_) }) }
        Run $c
    }
    "ranges" {
        if (-not $PayRun) { throw "Step 'ranges' needs -PayRun" }
        if (-not $Reference) { throw "Step 'ranges' needs -Reference (the pushed CDP_data workbooks)" }
        Need "Fx" $Fx
        Run (@("-m", "extractor.pay_ranges", "--fx", $Fx) + ($Reference | ForEach-Object { @("--reference", $_) }) +
             ($PayRun | ForEach-Object { @("--pay-run", $_) }))
    }
    "cdp-excel" {
        if (-not $PayRun) { throw "Step 'cdp-excel' needs -PayRun" }
        $c = @("-m", "extractor.cdp_excel", "--datapoints", $Combined) + ($PayRun | ForEach-Object { @("--pay-run", $_) })
        $c += ($NamesFrom | ForEach-Object { @("--names-from", $_) })
        if ($Fx) { $c += @("--fx", $Fx) } else { Write-Warning "no -Fx: CDP's rules are not applied here (the push dry run still applies them)" }
        if ($Reference) { Need "Fx" $Fx; $c += ($Reference | ForEach-Object { @("--reference", $_) }) }
        else { Write-Warning "no -Reference: values are not checked against the pay ranges already in CDP" }
        Run $c
    }
    "push-companies-dry" {
        Need "CdpFile" $CdpFile
        Run @("cdp_push\push_to_cdp.py", "companies", "--file", $CdpFile, "--project", $Project, "--dataset", $Dataset)
        Write-Host "Review the plan file, then run the --apply command it printed yourself." -ForegroundColor Yellow
    }
    "push-pay-dry" {
        Need "CdpFile" $CdpFile; Need "UploadedBy" $UploadedBy
        Run @("cdp_push\push_to_cdp.py", "pay", "--file", $CdpFile, "--project", $Project, "--dataset", $Dataset,
              "--uploaded-by", $UploadedBy)
        Write-Host "Review the plan file, then run the --apply command it printed yourself. Someone else promotes it in CDP." -ForegroundColor Yellow
    }
}
