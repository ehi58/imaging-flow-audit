# Does the engine's memory grow because of our parts? lab\engine-growth.ps1
# Three arms of 30 minutes on engine 4.7.0, each on wiped volumes and a new engine process:
# with our copies and stats channel, without them, and with them again. About 1 hour 50 minutes.
# The verdict's rule is in lab\driver\engine_growth.py and was fixed before the first run.
# It wipes the lab's volumes (lab data only) and leaves the lab stopped.
# Output in lab\logs: engine-growth.log, engine-growth-<arm>.json, engine-growth-<arm>-memory-split.tsv, engine-growth-result.json.
param([double]$Minutes = 30, [double]$Speed = 240)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$py = Join-Path $repo '.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$log = Join-Path $lab 'logs\engine-growth.log'
"engine growth test started $(Get-Date -Format o)" | Out-File -FilePath $log -Encoding utf8
Remove-Item (Join-Path $lab 'logs\engine-growth-*.json') -ErrorAction SilentlyContinue
foreach ($arm in @('with-1', 'without', 'with-2')) {
    & (Join-Path $lab 'down.ps1') -Wipe *>&1 | Out-File -FilePath $log -Append -Encoding utf8
    if ($arm -eq 'without') { & (Join-Path $lab 'up.ps1') -WithoutMonitorParts *>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
    else { & (Join-Path $lab 'up.ps1') *>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
    if ($LASTEXITCODE -ne 0) { Write-Host "The lab did not start for arm $arm. Read $log"; & (Join-Path $lab 'down.ps1') | Out-Null; exit 1 }
    & $py (Join-Path $lab 'driver\engine_growth.py') --arm $arm --minutes $Minutes --speed $Speed 2>&1 | Tee-Object -FilePath $log -Append
    if ($LASTEXITCODE -ne 0) { Write-Host "Arm $arm is void or did not run. The other arms still run; the comparison will say undecided." }
}
& (Join-Path $lab 'down.ps1') *>&1 | Out-File -FilePath $log -Append -Encoding utf8
& $py (Join-Path $lab 'driver\engine_growth.py') --compare 2>&1 | Tee-Object -FilePath $log -Append
$code = $LASTEXITCODE
Write-Host "The lab is stopped. Result: lab\logs\engine-growth-result.json"
exit $code
