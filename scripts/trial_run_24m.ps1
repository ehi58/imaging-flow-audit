# The 24-month trial run, one heavy job at a time. Run it in your own PowerShell window:
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\trial_run_24m.ps1
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\trial_run_24m.ps1 -SkipParity
#
# Steps, each with its own log in logs\:
#   1. pytest -q
#   2. run_all.py --months 24 --no-validate   (clean run, injected run, corrections stage)
#   3. scripts\parity_check.py                (the same run read through the v2.5.1 messages)
# A failed step does not stop the next one. The summary is logs\trial-run-summary.txt.
# -SkipParity leaves step 3 out. Use it only when the extract did not change since the last parity run.
# Step 2 exits 3 when a fix created a flag. The summary then says STOP.
# Synthetic data only. Nothing is pushed and nothing outside this folder is touched.

param([switch]$SkipParity)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Python: this folder's .venv, or IFA_PYTHON, or the .venv of the main checkout beside it.
$candidates = @(
    (Join-Path $root '.venv\Scripts\python.exe'),
    $env:IFA_PYTHON,
    (Join-Path (Split-Path -Parent $root) 'imaging-flow-audit\.venv\Scripts\python.exe')
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $candidates) { Write-Host 'No Python found. Set IFA_PYTHON to the venv python.exe.'; exit 2 }
$py = @($candidates)[0]

$env:PYTHONUTF8 = '1'          # logs are files, not a cp1252 console
$env:PYTHONUNBUFFERED = '1'    # so a log can be read while the step runs
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logs | Out-Null
$summary = Join-Path $logs 'trial-run-summary.txt'

$steps = @(
    @{ name = '1-pytest';    args = '-m pytest -q' },
    @{ name = '2-trial-run'; args = 'run_all.py --months 24 --no-validate' },
    @{ name = '3-parity';    args = 'scripts\parity_check.py' }
)
if ($SkipParity) { $steps = @($steps | Where-Object { $_.name -ne '3-parity' }) }

$rows = @()
$started = Get-Date
foreach ($s in $steps) {
    $log = Join-Path $logs ($s.name + '.log')
    Write-Host ("[{0:HH:mm:ss}] start {1}  (log: {2})" -f (Get-Date), $s.name, $log)
    $t = Get-Date
    # cmd does the redirect: PowerShell 5.1 turns a native program's stderr into errors.
    cmd /c "`"$py`" $($s.args) > `"$log`" 2>&1"
    $code = $LASTEXITCODE
    $mins = [math]::Round(((Get-Date) - $t).TotalMinutes, 1)
    Write-Host ("[{0:HH:mm:ss}] done  {1}  exit {2}  {3} min" -f (Get-Date), $s.name, $code, $mins)
    $rows += ("{0,-14} exit {1,-3} {2,7} min   {3:yyyy-MM-dd HH:mm} to {4:HH:mm}" -f $s.name, $code, $mins, $t, (Get-Date))
}

$head = git -C $root rev-parse --short HEAD
# The numbers of the corrections stage, as step 2 printed them.
$runLog = Join-Path $logs '2-trial-run.log'
$numbers = @()
if (Test-Path $runLog) { $numbers = @(Select-String -Path $runLog -Pattern '^(CORRECTIONS:|STOP:)' | ForEach-Object { $_.Line }) }
if (-not $numbers) { $numbers = @('CORRECTIONS: no line found in 2-trial-run.log. The corrections stage did not finish.') }
$out = @(
    "Trial run, 24 months, validation off. Synthetic data.",
    "Commit $head. Started $($started.ToString('yyyy-MM-dd HH:mm')), finished $((Get-Date).ToString('yyyy-MM-dd HH:mm')).",
    ""
) + $rows + @("") + $numbers + @(
    "",
    "Exit 0 = the step passed. pytest: 1 = some tests failed. trial-run: 3 = a fix created a flag. parity: 1 = the two forms differ, 2 = no run to read."
)
if ($SkipParity) { $out += "Parity step skipped (-SkipParity)." }
$out | Set-Content -Encoding utf8 $summary
Write-Host ''
$out | ForEach-Object { Write-Host $_ }
