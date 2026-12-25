# The upgrade rehearsal: lab\upgrade-rehearsal.ps1
# 1. Start Open Integration Engine 4.5.2, load the lab's channels, and save that engine's own exports.
# 2. Stop it. Start Open Integration Engine 4.7.0 and import the 4.5.2 exports.
# 3. Run C1 on the imported channels, seeds 1 and 2.
# The lab must be DOWN when this starts. It stops the lab when it ends. Synthetic data only.
param([int[]]$Seed = @(1, 2), [double]$Speed = 120)
$lab = $PSScriptRoot
$exports = Join-Path $lab 'run\export-oie-4.5.2'
Remove-Item $exports -Recurse -Force -ErrorAction SilentlyContinue
& (Join-Path $lab 'up.ps1') -Engine oie-4.5.2 -ExportTo $exports
$up = $LASTEXITCODE
& (Join-Path $lab 'down.ps1')
if ($up -ne 0) { Write-Host "Engine 4.5.2 did not start or export. Stopped."; exit 1 }
& (Join-Path $lab 'up.ps1') -Engine oie-4.7.0 -ChannelsFrom $exports
if ($LASTEXITCODE -ne 0) { Write-Host "Engine 4.7.0 did not import the 4.5.2 exports."; & (Join-Path $lab 'down.ps1'); exit 1 }
& (Join-Path $lab 'test.ps1') -Seed $Seed -Speed $Speed -Match 'test_c1_' -Log 'upgrade-rehearsal.log'
$code = $LASTEXITCODE
& (Join-Path $lab 'down.ps1')
if ($code -eq 0) { Write-Host "C1 passed on 4.7.0 with the channels exported from 4.5.2." } else { Write-Host "C1 failed on the imported channels. Read lab\logs\upgrade-rehearsal.log" }
exit $code
