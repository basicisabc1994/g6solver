# Run this review's tests (or named files) at a revision with the review's isolated environment.
# Usage: run_one.ps1 -Rev <sha> [-Files a.py,b.py] ; scratch root from $env:RVF6R1_SCRATCH (default: <this folder>\_runs)
param([string]$Rev = "HEAD", [string[]]$Files = @(), [string]$Python = $env:RVF6R1_PYTHON)
$ErrorActionPreference = "Stop"
if (-not $Python) { $Python = "python" }
if (-not $env:RVF6R1_SCRATCH) { $env:RVF6R1_SCRATCH = Join-Path $PSScriptRoot "_runs" }
$env:G6_CLAUDE = "C:\nonexistent\g6-no-host.exe"
$env:G6_CODEX = "C:\nonexistent\g6-no-host.exe"
$env:G6_DISABLE_LLM = "1"
Remove-Item Env:G6_ALLOW_UNCONFINED -ErrorAction SilentlyContinue
& $Python -B (Join-Path $PSScriptRoot "run.py") $Rev @Files
exit $LASTEXITCODE
