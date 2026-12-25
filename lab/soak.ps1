# C8, the soak test: lab\soak.ps1            12 real hours of synthetic days at lab speed 60
#                    lab\soak.ps1 -Hours 0.5  a short run (too short to judge memory; it will say so)
# The lab must be up on its main engine, on freshly wiped volumes, with jcmd access: lab\down.ps1 -Wipe, then lab\up.ps1 -JcmdAccess.
# The engine's rule (approved 19 December 2026) forces a full collection at the 1-hour baseline and at the end. jcmd comes
# from the JDK image pinned in lab\IMAGES.md. This script never pulls it.
# Run nothing else heavy beside it. It stops by itself. Then stop the lab: lab\down.ps1
# The memory rule is in lab\driver\memrule.py. Run its control first: python lab\driver\memrule_control.py
# Output in lab\logs: soak.log, soak-memory-split.tsv and soak-connections.tsv (every 30 seconds), soak-memory.tsv,
# soak-cycles.jsonl, soak-prunes.jsonl, soak-gc-oie.tsv, soak-gc-hapi.tsv, soak-engine-regions.tsv, soak-engine\, soak-result.json.
param([double]$Hours = 12, [double]$Speed = 60)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB."
# The soak does not run on an engine with native memory tracking on (lab\driver\tracking.py reads the engine itself).
if (Test-Path (Join-Path $lab 'run\nmt')) { Write-Host "The engine was started with native memory tracking, for the diagnosis. Run lab\down.ps1 -Wipe, then lab\up.ps1."; exit 2 }
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\tracking.py')
if ($LASTEXITCODE -ne 0) { Write-Host "The soak was not started."; exit 2 }
$jdk = 'eclipse-temurin@sha256:c4ca466f9ff25bdb4d28ff87199655c027d37b00226469e61d53f5fa11aae873'
docker image inspect $jdk *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "The JDK image for jcmd is not on this machine. Pull it by its digest first (lab\IMAGES.md). The soak was not started."; exit 2 }
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$logPath = Join-Path $lab 'logs\soak.log'
$env:PYTHONUTF8 = '1'
Write-Host "Soak test: $Hours real hours at lab speed $Speed. Log: $logPath"
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\soak.py') --hours $Hours --speed $Speed | Tee-Object -FilePath $logPath
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "The soak test passed." } else { Write-Host "The soak test did not pass. Read $logPath and lab\logs\soak-result.json" }
exit $code
