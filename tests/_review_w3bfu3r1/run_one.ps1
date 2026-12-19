param(
    [Parameter(Mandatory = $true)][string]$Revision,
    [Parameter(Mandatory = $true)][string]$Run,
    [string]$Python = $env:REVIEW_PYTHON,
    [string]$ScratchRoot = $env:REVIEW_BT_ROOT,
    [string[]]$Extra = @()
)
# Fresh isolated folders per run; no default holds a local path.
if (-not $Python) { $Python = 'python' }
if (-not $ScratchRoot) { throw 'Set REVIEW_BT_ROOT (or -ScratchRoot) to a scratch folder.' }
$base = Join-Path $ScratchRoot $Run
foreach ($d in 'cc', 'cx', 'h', 't') { New-Item -ItemType Directory -Force (Join-Path $base $d) | Out-Null }
$env:CLAUDE_CONFIG_DIR = Join-Path $base 'cc'
$env:CODEX_HOME = Join-Path $base 'cx'
$env:G6_HOME = Join-Path $base 'h'
$env:TMP = Join-Path $base 't'
$env:TEMP = Join-Path $base 't'
$env:REVIEW_SCRATCH_ROOT = Join-Path $base 't'
$env:G6_CLAUDE = 'C:\nonexistent\g6-no-host.exe'
$env:G6_CODEX = 'C:\nonexistent\g6-no-host.exe'
$env:G6_DISABLE_LLM = '1'
$runner = Join-Path $PSScriptRoot 'run.py'
$job = Start-Job -ScriptBlock { param($py, $runner, $rev, $extra) & $py -B $runner $rev @extra 2>&1 } -ArgumentList $Python, $runner, $Revision, $Extra
if (-not (Wait-Job $job -Timeout 300)) { Stop-Job $job; Receive-Job $job; Write-Output 'TIMEOUT after 300 s' }
else { Receive-Job $job }
Remove-Job $job -Force
