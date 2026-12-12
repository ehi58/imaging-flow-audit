# C8, the soak test: lab\soak.ps1            4 real hours of synthetic days at lab speed 60
#                    lab\soak.ps1 -Hours 0.5  a short run (too short to judge memory; it will say so)
# The lab must be up on its main engine (lab\up.ps1). Run nothing else heavy beside it.
# It stops by itself. Then stop the lab: lab\down.ps1
# Output: lab\logs\soak.log, soak-memory.tsv (every 30 seconds), soak-cycles.jsonl, soak-result.json.
param([double]$Hours = 4, [double]$Speed = 60)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB."
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$logPath = Join-Path $lab 'logs\soak.log'
$env:PYTHONUTF8 = '1'
Write-Host "Soak test: $Hours real hours at lab speed $Speed. Log: $logPath"
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\soak.py') --hours $Hours --speed $Speed | Tee-Object -FilePath $logPath
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "The soak test passed." } else { Write-Host "The soak test did not pass. Read $logPath and lab\logs\soak-result.json" }
exit $code
