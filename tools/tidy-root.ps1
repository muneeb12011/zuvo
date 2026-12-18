# Tidy the repo root (run once from D:\transfer\screen-agent, then commit):  powershell -File tools\tidy-root.ps1
# Moves engineering notes to docs\engineering, PC checklists to docs\checklists, release notes to docs\releases and
# one-off apply_*.py scripts to archive\. Uses git mv, so history follows every file. Safe to run twice.
# Kept in the root on purpose: README, LICENSE, PRIVACY.md (the installer ships it), GUIDE.md, ZUVO-WORKPLAN.md,
# ROADMAP.md, and every start/setup/check/build script (the installer and
# users' shortcuts use them by name).
$ErrorActionPreference = "Continue"
$keep = @("README.md", "LICENSE", "PRIVACY.md", "GUIDE.md", "ZUVO-WORKPLAN.md", "ROADMAP.md")
New-Item -ItemType Directory -Force docs\engineering, docs\checklists, docs\releases, archive | Out-Null
function Move-Tracked($src, $dst) {
  if (-not (Test-Path $src)) { return }
  $tracked = git ls-files -- $src
  if (-not $tracked) { return }  # not in git (your own file): left alone
  git mv -- $src $dst
  if ($LASTEXITCODE -eq 0) { Write-Host "moved $src -> $dst" } else { Write-Host "could not move $src" }
}
Get-ChildItem -File *-PC-CHECKLIST.md | ForEach-Object { Move-Tracked $_.Name "docs\checklists\$($_.Name)" }
Get-ChildItem -File release-notes-*.md | ForEach-Object { Move-Tracked $_.Name "docs\releases\$($_.Name)" }
Get-ChildItem -File *.md | Where-Object { $keep -notcontains $_.Name } | ForEach-Object { Move-Tracked $_.Name "docs\engineering\$($_.Name)" }
foreach ($f in @(Get-ChildItem -File apply_*.py | ForEach-Object Name) + @("ck.css", "zz-selftest2.cmd", "try-headsup.cmd", "make-key-fix-patch.cmd")) {
  Move-Tracked $f "archive\$f"
}
Write-Host "`nDone. Check with: git status   then commit."
