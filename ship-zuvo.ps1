# Ship a Zuvo hot patch: build the HUD, commit, push, make the signed patch, upload it.
# Run:  powershell -ExecutionPolicy Bypass -File D:\transfer\screen-agent\ship-zuvo.ps1 -Notes "What changed"
# Stops at the first error. The patch is uploaded only when make_patch prints "Patch N for Zuvo".
param([Parameter(Mandatory = $true)][string]$Notes)

# Exit codes are checked after every step ("Continue": Windows PowerShell treats git/gh progress on stderr as errors).
$ErrorActionPreference = "Continue"
$gh = "C:\Program Files\GitHub CLI\gh.exe"
Set-Location $PSScriptRoot

function Run([string]$what, [scriptblock]$cmd) {
    Write-Host "`n== $what" -ForegroundColor Cyan
    & $cmd
    if ($LASTEXITCODE -ne 0) { Write-Host "Stopped: $what failed (exit $LASTEXITCODE)." -ForegroundColor Red; exit 1 }
}

Push-Location frontend
Run "Build the HUD" { npm run build }
Pop-Location

Run "Stage Zuvo's changes" { git add backend/app backend/tests frontend/src frontend/ui-test/*.js ship-zuvo.ps1 }
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    Run "Commit" { git commit -m $Notes }
} else { Write-Host "`n== Nothing new to commit" -ForegroundColor Cyan }
Run "Push" { git push }

Write-Host "`n== Build the hot patch" -ForegroundColor Cyan
$out = python tools\make_patch.py --notes $Notes 2>&1 | Out-String
Write-Host $out
if ($LASTEXITCODE -ne 0 -or $out -notmatch "Patch \d+ for Zuvo") {
    Write-Host "Stopped: make_patch didn't build a new patch, so nothing was uploaded (the old patch stays live)." -ForegroundColor Red
    exit 1
}
Run "Upload the hot patch" { & $gh release upload hotpatches release-patch\patch.json release-patch\patch.json.sig release-patch\patch.zip --clobber }
Write-Host "`nDone. Installed copies pick it up on their next check (every 6 hours) and apply it on restart." -ForegroundColor Green
