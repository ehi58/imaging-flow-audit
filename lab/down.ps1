# Stop the lab: lab\down.ps1
# -Wipe also deletes the lab's data volumes (Postgres, Orthanc). FHIR data is in memory and always goes.
param([switch]$Wipe)
$lab = $PSScriptRoot
$a = @('compose', '-f', (Join-Path $lab 'compose.yaml'), '--env-file', (Join-Path $lab '.env'), 'down', '--remove-orphans')
if ($Wipe) { $a += '--volumes'; Write-Host "Stopping the lab and deleting its data volumes..." } else { Write-Host "Stopping the lab (data volumes kept)..." }
docker @a
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose down failed."; exit 1 }
Write-Host "The lab is stopped."
