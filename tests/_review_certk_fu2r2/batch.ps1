# Batch regression driver for this review (no paths stored; Lean read from the environment).
param([string]$Rev = '9d889b89', [string]$SuiteList)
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
  $res = Join-Path $here ("results\{0}-{1}.json" -f $parts[0], $Rev.Substring(0,8))
  $summary = & $py -X utf8 -B -c "import json,sys,collections; d=json.load(open(sys.argv[1],encoding='utf-8')); c=collections.Counter(r['outcome'] for f in d['files'] for r in f['reports']); bad=[r['node'].split('::')[-1] for f in d['files'] for r in f['reports'] if r['outcome']=='failed']; print(dict(c), bad[:12], 'STOPPED' if any('STOPPED' in f['output_tail'] for f in d['files']) else '')" $res
  "{0} {1} exit={2} secs={3:N0} {4}" -f $Rev, $s, $code, ((Get-Date) - $t0).TotalSeconds, $summary
}
