# Stop the lab: lab\down.ps1
# -Wipe also deletes the lab's data volumes (Postgres, Orthanc, worklists). FHIR data is in memory and always goes.
param([switch]$Wipe)
$lab = $PSScriptRoot
# The diagnosis file is named too, so -Wipe also deletes its small /tmp volume (the soak's jcmd volume has the same name). It changes nothing else about a stop.
$a = @('compose', '-f', (Join-Path $lab 'compose.yaml'), '-f', (Join-Path $lab 'compose.nmt.yaml'), '--env-file', (Join-Path $lab '.env'), 'down', '--remove-orphans')
if ($Wipe) { $a += '--volumes'; Write-Host "Stopping the lab and deleting its data volumes..." } else { Write-Host "Stopping the lab (data volumes kept)..." }
docker @a
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose down failed."; exit 1 }
Remove-Item (Join-Path $lab 'run\engine') -ErrorAction SilentlyContinue
if ($Wipe) { Remove-Item (Join-Path $lab 'run\nmt') -ErrorAction SilentlyContinue }
Write-Host "The lab is stopped."
