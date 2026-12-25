# Engine diagnosis: lab\engine-diagnosis.ps1            12 hours of the soak's load, engine 4.7.0, native memory tracking on
#                   lab\engine-diagnosis.ps1 -Hours 7  a shorter run
#                   lab\engine-diagnosis.ps1 -Hours 6 -HeapPreTouch   the cause test: heap at full size and touched at start (files start diagnosis-pretouch)
#                   lab\engine-diagnosis.ps1 -Check     the lab must be up with tracking; only checks that jcmd can read it
# It finds where the engine's process memory grows. It gives no pass or fail and is not judged by the memory rule.
# It wipes the lab's volumes, starts the lab with lab\compose.nmt.yaml, runs, and stops the lab (data kept).
# jcmd comes from the JDK image pinned in lab\IMAGES.md. This script never pulls it: pull it once by its digest first.
# Output in lab\logs: diagnosis.log, diagnosis-nmt\NNN.txt (one tracking snapshot every 30 minutes), diagnosis-nmt.jsonl,
# diagnosis-memory-split.tsv, diagnosis-connections.tsv, diagnosis-cycles.jsonl, diagnosis-prunes.jsonl, diagnosis-result.json.
param([double]$Hours = 12, [double]$Speed = 60, [switch]$Check, [switch]$HeapPreTouch)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$py = Join-Path $repo '.venv\Scripts\python.exe'
$driver = Join-Path $lab 'driver\engine_diagnosis.py'
$env:PYTHONUTF8 = '1'
if ($Check) { & $py $driver --check; exit $LASTEXITCODE }
$jdk = 'eclipse-temurin@sha256:c4ca466f9ff25bdb4d28ff87199655c027d37b00226469e61d53f5fa11aae873'
docker image inspect $jdk *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "The JDK image for jcmd is not on this machine. Pull it by its digest first (lab\IMAGES.md). Stopped."; exit 2 }
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$stem = if ($HeapPreTouch) { 'diagnosis-pretouch' } else { 'diagnosis' }
$logPath = Join-Path $lab "logs\$stem.log"
& (Join-Path $lab 'down.ps1') -Wipe
if ($LASTEXITCODE -ne 0) { exit 1 }
& (Join-Path $lab 'up.ps1') -NativeMemoryTracking -HeapPreTouch:$HeapPreTouch
if ($LASTEXITCODE -ne 0) { Write-Host "The lab did not start."; exit 1 }
Write-Host "Engine diagnosis: $Hours real hours at lab speed $Speed. Log: $logPath"
$more = @('--stem', $stem)
if ($HeapPreTouch) { $more += @('--address-ranges', '--label', 'engine diagnosis cause test, heap at full size and touched at start, native memory tracking on') }
& $py $driver --hours $Hours --speed $Speed @more | Tee-Object -FilePath $logPath
$code = $LASTEXITCODE
& (Join-Path $lab 'down.ps1')
Write-Host "The lab is stopped. Result: lab\logs\$stem-result.json"
exit $code
