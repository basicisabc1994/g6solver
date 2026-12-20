# SPDX-License-Identifier: Apache-2.0
# Runs the oss test suite in three pytest processes, so no one process holds the whole suite in memory.
# Usage, from anywhere:  powershell -File oss/tools/suite_split.ps1 [-Python <python.exe>] [-Log <file>] [-Shard K/N]
# Writes each group's summary (every FAILED and ERROR line, then its count) to the log, and its whole output beside it
# (<log>.group<n>.txt), and exits non-zero if any group failed. With -Shard K/N each group runs only the tests in shard
# K's files (the tests/g6_shard.py plugin), so N CI jobs share the suite, each inside the hosted runner's time limit.
param(
    [string]$Python = "",
    [string]$Log = (Join-Path ([System.IO.Path]::GetTempPath()) "g6-suite-split.log"),
    [string]$Shard = ""
)
$ErrorActionPreference = "Continue"
$oss = Split-Path -Parent $PSScriptRoot
Set-Location $oss
if (-not $Python) {
    $venv = Join-Path $oss ".venv\Scripts\python.exe"
    if (Test-Path $venv) { $Python = $venv } else { $Python = "python" }
}
Remove-Item $Log, "$Log.group*.txt" -ErrorAction SilentlyContinue
# The reviewer-evidence folders (tests/_review_*) are left out: their conftests set the temporary folder and G6_HOME
# for the whole process they load in. CI runs each in its own process instead, as a step that does not block (0.3.0).
$all = Get-ChildItem tests | Where-Object { $_.Name -ne "__pycache__" -and $_.Name -ne "conftest.py" -and
                                            $_.Name -notlike "_review_*" } |
    ForEach-Object { "tests/" + $_.Name }
$big = @("tests/workforce", "tests/metaharness", "tests/research")
$rest = @($all | Where-Object { $big -notcontains $_ })
$half = [math]::Ceiling($rest.Count / 2)
$groups = @(@($big), @($rest[0..($half - 1)]), @($rest[$half..($rest.Count - 1)]))
$failed = 0
$n = 0
foreach ($g in $groups) {
    $n++
    "== group $n : $($g -join ' ')" | Add-Content $Log
    $only = @(); if ($Shard) { $only = @("-p", "tests.g6_shard", "--g6-shard", $Shard) }
    & $Python -u -m pytest -vv --timeout=900 --timeout-method=thread --durations=50 -p no:cacheprovider @only @g 2>&1 |
        ForEach-Object { "$_" } | Tee-Object -FilePath "$Log.group$n.txt"
    $code = $LASTEXITCODE
    $out = @(Get-Content "$Log.group$n.txt")
    @($out | Where-Object { $_ -match '^(FAILED|ERROR) ' }) + @($out | Select-Object -Last 1) | Add-Content $Log
    "group $n exit $code" | Add-Content $Log
    if ($code -ne 0) { $failed++ }
}
"done, $failed group(s) failed" | Add-Content $Log
Write-Output "log: $Log"
exit $failed
