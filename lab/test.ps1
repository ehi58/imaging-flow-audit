# Run the lab's connection tests: lab\test.ps1        every test, seeds 1 and 2, on the engine that is up
#                                 lab\test.ps1 -Seed 1                one seed
#                                 lab\test.ps1 -Only versions         the version set only: C1, C2, C3, C5, C6
#                                 lab\test.ps1 -Only main -Volumes 300    skip the 1,500-exam volume run
#                                 lab\test.ps1 -Match "c7 or c10"     tests whose name matches
# The lab must be up (lab\up.ps1). Every test on both seeds takes about 75 minutes at speed 120.
# Numbers go to lab\logs\connection-results.jsonl. The full output goes to lab\logs\test-connections.log.
param([int[]]$Seed = @(1, 2), [double]$Speed = 120, [ValidateSet('', 'versions', 'main')][string]$Only = '', [string]$Match = '', [int[]]$Volumes = @(300, 1500), [string]$Log = 'test-connections.log')
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB."
if (Test-Path (Join-Path $lab 'run\nmt')) { Write-Host "The engine was started with native memory tracking, for the diagnosis. Run lab\down.ps1 -Wipe, then lab\up.ps1."; exit 2 }
# The same question asked of the engine itself (lab\driver\tracking.py). It refuses on "on" and on "could not read".
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\tracking.py')
if ($LASTEXITCODE -ne 0) { Write-Host "The connection tests were not started."; exit 2 }
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$logPath = Join-Path $lab "logs\$Log"
$env:PYTHONUTF8 = '1'
$env:LAB_SEEDS = ($Seed -join ',')
$env:LAB_SPEED = "$Speed"
$env:LAB_VOLUMES = ($Volumes -join ',')
$a = @('-m', 'pytest', (Join-Path $lab 'tests\test_connections.py'), '-v', '--tb=short', '-W', 'ignore')
if ($Only) { $a += @('-m', $Only) }
if ($Match) { $a += @('-k', $Match) }
Write-Host "Running the connection tests for seed(s) $($Seed -join ', ') at speed $Speed. Log: $logPath"
& (Join-Path $repo '.venv\Scripts\python.exe') @a | Tee-Object -FilePath $logPath
$code = $LASTEXITCODE
if ($code -eq 0) { Write-Host "All the connection tests that ran passed." } else { Write-Host "A connection test failed. Read $logPath" }
exit $code
