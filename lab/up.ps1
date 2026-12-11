# Start the lab: lab\up.ps1
# It checks free memory first (rule 8), starts the containers, waits until they answer,
# and loads the engine's channels. Logs: docker compose -f lab\compose.yaml logs <service>
param([switch]$SkipMemoryCheck)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
if (-not (Test-Path (Join-Path $lab '.env'))) { Write-Host "No lab\.env. Run lab\setup.ps1 first."; exit 2 }
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB. The lab needs 8 GB free. Close Chrome and Brave before a run."
if ($freeGb -lt 8 -and -not $SkipMemoryCheck) { Write-Host "Less than 8 GB free. Stopped."; exit 3 }
if (Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*imaging-flow-audit*' -and $_.WorkingSet64 -gt 1GB }) {
    Write-Host "A pipeline run looks active. Never run the lab beside it. Stopped."; exit 3
}
Write-Host "Starting the lab containers (ports on 127.0.0.1 only)..."
docker compose -f (Join-Path $lab 'compose.yaml') --env-file (Join-Path $lab '.env') up -d --quiet-pull
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose up failed."; exit 1 }
Write-Host "Waiting for the services, then loading the engine channels..."
& (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'engine\configure.py')
if ($LASTEXITCODE -ne 0) { Write-Host "The engine setup failed. See the message above."; exit 1 }
Write-Host "The lab is up. Stop it with lab\down.ps1"
