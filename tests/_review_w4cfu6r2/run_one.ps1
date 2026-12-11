# One isolated review run: fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP; missing host programs;
# no model; one test file; a hard 300 s wall-clock limit.
#   powershell -NoProfile -File tests/_review_w4cfu6r2/run_one.ps1 -Rev 1291ff43 -Target findings [-Bt <scratch>] [-Mutate name] [-Extra "-k name"]
# Defaults come from TEMP and $PSScriptRoot (no local paths); set G6_REVIEW_PYTHON to choose the interpreter.
param(
    [Parameter(Mandatory = $true)][string]$Rev,
    [string]$Target = "findings",
    [string]$Bt = (Join-Path ([System.IO.Path]::GetTempPath()) "rv2_w4cfu6"),
    [string]$Python = $(if ($env:G6_REVIEW_PYTHON) { $env:G6_REVIEW_PYTHON } else { Join-Path $PSScriptRoot "..\..\.venv\Scripts\python.exe" }),
    [string]$Mutate = "",
    [string]$Extra = "",
    [int]$Seconds = 300
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = (Resolve-Path (Join-Path $here "..\..")).Path
$name = ($Target -replace "[^A-Za-z0-9]", "_")
$run = Join-Path $Bt ("{0}-{1}-{2}" -f $Rev.Substring(0, [Math]::Min(8, $Rev.Length)), $name.Substring(0, [Math]::Min(40, $name.Length)), [guid]::NewGuid().ToString("N").Substring(0, 8))
foreach ($sub in "cc", "cx", "h", "t", "bt") { New-Item -ItemType Directory -Force (Join-Path $run $sub) | Out-Null }
$env:CLAUDE_CONFIG_DIR = Join-Path $run "cc"
$env:CODEX_HOME = Join-Path $run "cx"
$env:G6_HOME = Join-Path $run "h"
$env:TMP = Join-Path $run "t"
$env:TEMP = Join-Path $run "t"
$env:TMPDIR = Join-Path $run "t"
$env:G6_CLAUDE = "C:\nonexistent\g6-no-host.exe"
$env:G6_CODEX = "C:\nonexistent\g6-no-host.exe"
$env:G6_DISABLE_LLM = "1"
$env:W4CFU6R2_RUN = $run
$env:W4CFU6R2_SNAPSHOTS = Join-Path $Bt "_snapshots"
Remove-Item Env:G6_ALLOW_UNCONFINED -ErrorAction SilentlyContinue
$log = Join-Path $run "out.txt"
$arguments = @("-B", (Join-Path $here "run.py"), $Rev, "--target", $Target, "--basetemp", (Join-Path $run "bt"), "-p", "no:cacheprovider")
if ($Mutate) { $arguments += @("--mutate", $Mutate) }
if ($Extra) { $arguments += $Extra.Split(" ") }
$process = Start-Process -FilePath $Python -ArgumentList $arguments -WorkingDirectory $repo -NoNewWindow -PassThru `
    -RedirectStandardOutput $log -RedirectStandardError (Join-Path $run "err.txt")
$null = $process.Handle
if (-not $process.WaitForExit($Seconds * 1000)) {
    & taskkill /PID $process.Id /T /F | Out-Null
    "TIMEOUT after $Seconds s" | Add-Content $log
}
Get-Content $log | Select-Object -Last 40
Get-Content (Join-Path $run "err.txt") | Select-Object -Last 15
"EXIT: $($process.ExitCode)  RUN: $run"
