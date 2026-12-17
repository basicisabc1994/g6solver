# Sequential regression batch: one test file per runner process (each bounded at 300 s by run_review.py).
# Usage: regress.ps1 -Python <absolute python 3.12 path> [-Rev 7ce755dc] [-Out regress.txt] [-Set main|other]
param([Parameter(Mandatory = $true)][string]$Python, [string]$Rev = '7ce755dc',
      [string]$Out = 'regress.txt', [string]$Set = 'main')
$R = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $R
$env:G6_CLAUDE = 'C:\nonexistent\g6-no-host.exe'
$env:G6_CODEX = 'C:\nonexistent\g6-no-host.exe'
$env:G6_DISABLE_LLM = '1'
$deselect = @(
  '--deselect=tests/_review_w2bp2r4/test_adversarial.py::test_interleaved_mcp_review_keeps_its_own_receipt_links',
  '--deselect=tests/_review_w2bp2r4/test_adversarial.py::test_direct_python_and_mcp_expose_the_same_mounted_route',
  '--deselect=tests/_review_w2bp2r2/test_adversarial.py::test_blocked_policy_read_returns_by_deadline',
  '--deselect=tests/_review_w2bp2r1/test_review.py::test_disk_record_can_bind_in_this_sandbox')
# pytest-timeout is auto-loaded by this interpreter; only its options are passed.
$timeout = @('--timeout=60', '--timeout-method=thread')
if ($Set -eq 'main') {
  $jobs = @(
    @('tests/_review_w2bp2fu3r2/test_adversarial.py', 'tests._review_w2bp2fu3r2.review_fixtures'),
    @('tests/_review_w2bp2fu3r2/test_acceptance.py', 'tests._review_w2bp2fu3r2.review_fixtures'),
    @('tests/_review_w2bp2fu3r1/test_adversarial.py', 'tests._review_w2bp2fu3r1.review_fixtures'),
    @('tests/_review_w2bp2fu3r1/test_acceptance.py', 'tests._review_w2bp2fu3r1.review_fixtures'),
    @('tests/harness/test_w2b_p2_fu3_repair3.py', ''),
    @('tests/harness/test_w2b_p2_fu3_repair2c.py', ''),
    @('tests/harness/test_w2b_p2_fu3_repair2.py', ''),
    @('tests/harness/test_w2b_p2_fu3_repair1.py', ''),
    @('tests/_review_w2bp2fu4/test_adversarial.py', 'tests._review_w2bp2fu4.review_fixtures'),
    @('tests/_review_w2bp2fu3/test_adversarial.py', 'tests._review_w2bp2fu3.review_fixtures'),
    @('tests/_review_w2bp2fu2r3/test_adversarial.py', 'tests._review_w2bp2fu2r3.review_fixtures'),
    @('tests/_review_w2bp2fu2r3/test_acceptance.py', 'tests._review_w2bp2fu2r3.review_fixtures'),
    @('tests/_review_w2bp2r4/test_adversarial.py', 'tests._review_w2bp2r4.review_fixtures'),
    @('tests/harness/test_w2b_p2_fu2_repair3c2.py', '')
  )
} else {
  $jobs = @(
    @('tests/_review_w2bp2fu2r2/test_adversarial.py', 'tests._review_w2bp2fu2r2.review_fixtures'),
    @('tests/_review_w2bp2fu2r2/test_acceptance.py', 'tests._review_w2bp2fu2r2.review_fixtures'),
    @('tests/_review_w2bp2fu2r1/test_adversarial.py', 'tests._review_w2bp2fu2r1.review_fixtures'),
    @('tests/_review_w2bp2fu2/test_adversarial.py', 'tests._review_w2bp2fu2.review_fixtures'),
    @('tests/_review_w2bp2fu1/test_adversarial.py', 'tests._review_w2bp2fu1.review_fixtures'),
    @('tests/_review_w2bp2r4/test_known_followup_boundary.py', 'tests._review_w2bp2r4.review_fixtures'),
    @('tests/_review_w2bp2r4/test_regression_lane_memory.py', 'tests._review_w2bp2r4.review_fixtures'),
    @('tests/_review_w2bp2r4/test_regression_r1_memory.py', 'tests._review_w2bp2r4.review_fixtures'),
    @('tests/_review_w2bp2r3/test_adversarial.py', ''),
    @('tests/_review_w2bp2r3/test_reply_preservation.py', ''),
    @('tests/_review_w2bp2r2/test_adversarial.py', ''),
    @('tests/_review_w2bp2r1/test_review.py', ''),
    @('tests/_review_w2bp2r1/test_helper_baseline.py', ''),
    @('tests/harness/test_w2b_p2_fu2_repair3.py', ''),
    @('tests/harness/test_w2b_p2_fu2_repair3c.py', ''),
    @('tests/harness/test_w2b_p2_repair1.py', ''),
    @('tests/harness/test_w2b_p2_repair2.py', ''),
    @('tests/harness/test_w2b_p2_repair3.py', '')
  )
}
$summary = Join-Path $PSScriptRoot $Out
Set-Content -Path $summary -Value "REV $Rev" -Encoding utf8
foreach ($job in $jobs) {
  $extra = @()
  if ($job[1]) { $extra += "--plugin=$($job[1])" }
  if ($job[0] -match '_review_w2bp2fu[12]/') { $extra += $timeout }
  $log = & $Python tests\_review_w2bp2fu3r3\run_review.py $Rev $job[0] -q --tb=line -rfE @deselect @extra 2>&1 | Out-String
  $lines = ($log -split "`n") | Where-Object { $_ -match '^(FAILED|ERROR) |passed|failed|RUNNER TIMEOUT|HARD TIMEOUT|no tests ran' } | Select-Object -Last 40
  Add-Content -Path $summary -Value ("=== " + $job[0]) -Encoding utf8
  Add-Content -Path $summary -Value $lines -Encoding utf8
}
Add-Content -Path $summary -Value "DONE" -Encoding utf8
