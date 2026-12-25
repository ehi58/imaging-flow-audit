# Play one synthetic day into the running lab: lab\run.ps1 -Speed 60 -Seed 1
# -Faults M02,M03 will switch faults on. Fault plans arrive with the scenarios; until then it stops with a note.
# The lab must be up (lab\up.ps1). Output goes to the screen and to lab\logs\run-<seed>.log.
param([double]$Speed = 60, [int]$Seed = 1, [string[]]$Faults = @())
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$log = Join-Path $lab "logs\run-$Seed.log"
Write-Host "Playing a synthetic day: seed $Seed, speed $Speed. Log: $log"
$env:PYTHONUTF8 = '1'
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\run_day.py') --speed $Speed --seed $Seed --faults ($Faults -join ',') | Tee-Object -FilePath $log
exit $LASTEXITCODE
