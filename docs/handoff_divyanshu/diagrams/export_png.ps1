# Renders each diagram's SVG to a 2560x1440 PNG with Edge (headless); no Playwright needed.
#   powershell -ExecutionPolicy Bypass -File docs\handoff_divyanshu\diagrams\export_png.ps1
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$edge = @("C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
          "C:\Program Files\Microsoft\Edge\Application\msedge.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $edge) { throw "Microsoft Edge not found" }
Get-ChildItem $here -Filter *.svg | ForEach-Object {
    $wrap = Join-Path $env:TEMP ("dd_" + $_.BaseName + ".html")
    $svg = Get-Content $_.FullName -Raw
    $h = [regex]::Match($svg, 'viewBox="0 0 \d+ (\d+)"').Groups[1].Value
    "<!DOCTYPE html><html><head><meta charset='UTF-8'><style>html,body{margin:0;padding:0;background:#F5F7F9}svg{display:block;width:1280px}</style></head><body>$svg</body></html>" |
        Set-Content -Path $wrap -Encoding UTF8
    $png = Join-Path $here ($_.BaseName + ".png")
    $profile = Join-Path $env:TEMP ("dd_profile_" + [guid]::NewGuid().ToString("N"))
    $args = @("--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
              "--user-data-dir=$profile", "--force-device-scale-factor=2", "--window-size=1280,$h",
              "--screenshot=$png", ("file:///" + ($wrap -replace '\\', '/')))
    $p = Start-Process -FilePath $edge -ArgumentList $args -PassThru -WindowStyle Hidden
    if (-not $p.WaitForExit(60000)) { $p.Kill(); Write-Warning "$($_.BaseName): timed out" }
    Remove-Item $profile -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $png) { Write-Output "$($_.BaseName).png" }
}
