# Take maintainer-only files off GitHub while keeping them on this PC. Run once from the repo root, then commit:
#   powershell -ExecutionPolicy Bypass -File tools\clean-repo.ps1
# Nothing is deleted from disk: `git rm --cached` only stops tracking. .gitignore keeps them out from now on.
$ErrorActionPreference = "Continue"
$private = @("archive", "docs/checklists", "ZUVO-WORKPLAN.md", "publish-beta2.cmd")
foreach ($p in $private) {
  if (git ls-files -- $p) { git rm -r --cached --quiet -- $p; Write-Host "untracked $p (still on disk)" }
}
if (Test-Path _github-templates) {
  Copy-Item _github-templates\* .github -Recurse -Force
  Remove-Item _github-templates -Recurse -Force
  Write-Host "moved the issue and PR templates into .github"
}
git add .gitignore README.md CHANGELOG.md CONTRIBUTING.md SECURITY.md ROADMAP.md .github tools/clean-repo.ps1
Write-Host "`nReady. Review with: git status   then: git commit -m 'Clean repo root' ; git push"
