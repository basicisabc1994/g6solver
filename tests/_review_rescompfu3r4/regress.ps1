# Run every prior research-comp suite at one revision: powershell -File regress.ps1 REV
param([string]$Rev)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent (Split-Path -Parent $here)
$py = $env:G6_REVIEW_PYTHON
$log = Join-Path $here ("runs\regress-" + $Rev + ".log")
$suites = @()
$suites += (Get-ChildItem (Join-Path $repo "tests") -Directory -Filter "_review_rescomp*" |
    Where-Object { $_.Name -ne "_review_rescompfu3r4" } | ForEach-Object { $_.Name })
$suites += (Get-ChildItem (Join-Path $repo "tests\research") -Filter "test_research_comp*.py" | ForEach-Object { $_.BaseName })
$suites += @("core/test_doctor.py", "core/test_mcp_invoke_envelope.py", "core/test_invoke_parity.py")
foreach ($suite in $suites) {
    $out = & $py (Join-Path $here "run_review.py") $Rev --suite $suite -q 2>&1 | Out-String
    $run = ([regex]::Match($out, "RUN=(\d+)")).Groups[1].Value
    $tail = ([regex]::Matches($out, "(?m)^=+ .*(passed|failed|error).* =+$") | Select-Object -Last 1).Value
    Add-Content -Path $log -Value ("{0} {1} RUN={2} {3}" -f $Rev, $suite.Replace("/", "__").Replace(".py", ""), $run, $tail) -Encoding utf8
}
Add-Content -Path $log -Value "DONE" -Encoding utf8
