# Run the lab's connection tests: lab\test.ps1   (or: lab\test.ps1 -Seed 1)
# The lab must be up (lab\up.ps1). Each seed plays two synthetic days, about 9 minutes per seed at speed 120.
# Numbers go to lab\logs\connection-results.jsonl. The full output goes to lab\logs\test-connections.log.
param([int[]]$Seed = @(1, 2), [double]$Speed = 120)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB."
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$log = Join-Path $lab 'logs\test-connections.log'
$env:PYTHONUTF8 = '1'
$env:LAB_SEEDS = ($Seed -join ',')
$env:LAB_SPEED = "$Speed"
Write-Host "Running connection tests C1, C2, C3 and C5 for seed(s) $($Seed -join ', ') at speed $Speed. Log: $log"
& (Join-Path $repo '.venv\Scripts\python.exe') -m pytest (Join-Path $lab 'tests\test_connections.py') -v --tb=short -W ignore | Tee-Object -FilePath $log
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "All connection tests passed." } else { Write-Host "A connection test failed. Read $log" }
exit $code
