# Batch regression driver for this review (no paths stored; Lean read from the environment).
param([string]$Rev = '5ac15672', [string]$SuiteList)
$Suites = $SuiteList -split ';'
$py = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
$env:G6_LEAN = Join-Path $env:USERPROFILE '.elan\toolchains\leanprover--lean4---v4.32.0\bin\lean.exe'
$env:CERTK_REVIEW_LEAN = $env:G6_LEAN
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent (Split-Path -Parent $here)
Set-Location $root
foreach ($s in $Suites) {
  $parts = $s -split '\|', 2
  $extra = @()
  if ($parts.Count -gt 1) { $extra = @('-k', $parts[1]) }
  $t0 = Get-Date
  & $py -X utf8 -B (Join-Path $here 'run_review.py') --rev $Rev --suite $parts[0] @extra *> $null
  $code = $LASTEXITCODE
  if ($parts.Count -gt 1) { $res = Join-Path $here ("results\{0}-{1}.json" -f $parts[0], $Rev.Substring(0,8)); if (Test-Path $res) { Move-Item -Force $res (Join-Path $here ("results\{0}-k{1}-{2}.json" -f @($parts[0], ([Math]::Abs($parts[1].GetHashCode()) % 1000), $Rev.Substring(0,8)))) } }
  "{0} {1} exit={2} secs={3:N0}" -f $Rev, $s, $code, ((Get-Date) - $t0).TotalSeconds
}