# Ship the reverse engineering lab: publish the signed palimpsest package, then the Zuvo hot patch.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File D:\transfer\screen-agent\ship-relab.ps1
# Stops at the first error. The hot patch is uploaded only when make_patch prints "Patch N for Zuvo".
param([string]$Palimpsest = "D:\transfer\automation tool\palimpsest")

# Exit codes are checked after every step. "Continue" because Windows PowerShell turns any stderr line of a
# native program (git and gh write progress there) into an error when it is "Stop".
$ErrorActionPreference = "Continue"
$gh = "C:\Program Files\GitHub CLI\gh.exe"
Set-Location $PSScriptRoot

function Run([string]$what, [scriptblock]$cmd) {
    Write-Host "`n== $what" -ForegroundColor Cyan
    & $cmd
    if ($LASTEXITCODE -ne 0) { Write-Host "Stopped: $what failed (exit $LASTEXITCODE)." -ForegroundColor Red; exit 1 }
}

# 1. The lab package (release "re-lab")
Run "Build the signed lab package" { python tools\make_relab_pack.py --src $Palimpsest }
& $gh release view re-lab *> $null
if ($LASTEXITCODE -ne 0) {
    Run "Create the re-lab release" { & $gh release create re-lab --title "Reverse engineering lab" --notes "palimpsest re-lab for Zuvo" --prerelease }
}
Run "Upload the lab package" { & $gh release upload re-lab release-relab\relab.json release-relab\relab.json.sig release-relab\relab.zip --clobber }

# 2. The Zuvo hot patch
Run "Stage Zuvo's changes" { git add backend/app backend/tests tools/make_relab_pack.py ship-relab.ps1 .gitignore }
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    Run "Commit" { git commit -m "Reverse engineering lab for every user: signed download, own env, daily updates" }
} else { Write-Host "`n== Nothing new to commit" -ForegroundColor Cyan }
Run "Push" { git push }

Write-Host "`n== Build the hot patch" -ForegroundColor Cyan
$out = python tools\make_patch.py --notes "Reverse engineering lab" 2>&1 | Out-String
Write-Host $out
if ($LASTEXITCODE -ne 0 -or $out -notmatch "Patch \d+ for Zuvo") {
    Write-Host "Stopped: make_patch didn't build a new patch, so nothing was uploaded (the old patch stays live)." -ForegroundColor Red
    exit 1
}
Run "Upload the hot patch" { & $gh release upload hotpatches release-patch\patch.json release-patch\patch.json.sig release-patch\patch.zip --clobber }

Write-Host "`nDone. In Zuvo: Office & Automation > Reverse engineering lab > set up, or say 'set up my reverse engineering lab'." -ForegroundColor Green
