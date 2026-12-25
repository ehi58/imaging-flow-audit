# C9, the engine version test: lab\test-versions.ps1
# It runs C1, C2, C3, C5 and C6 on each engine, one engine at a time, on seeds 1 and 2.
# Every engine loads the same channel exports from lab\engine\channels.
# About 35 minutes per engine. The lab must be DOWN when this starts. It stops the lab when it ends.
#
# Open Integration Engine 4.5.2 and Mirth Connect 3.12.0 have known flaws. They are test targets only.
# This script is the only thing that should start them. They listen on 127.0.0.1 only and get synthetic data only.
param([string[]]$Engines = @('mirth-3.12.0', 'oie-4.5.2', 'oie-4.7.0'), [int[]]$Seed = @(1, 2), [double]$Speed = 120)
$lab = $PSScriptRoot
$failed = @()
foreach ($engine in $Engines) {
    Write-Host "=== $engine ==="
    & (Join-Path $lab 'up.ps1') -Engine $engine
    if ($LASTEXITCODE -ne 0) { $failed += "$engine (did not start)"; & (Join-Path $lab 'down.ps1'); continue }
    & (Join-Path $lab 'test.ps1') -Seed $Seed -Speed $Speed -Only versions -Log "test-versions-$engine.log"
    if ($LASTEXITCODE -ne 0) { $failed += $engine }
    & (Join-Path $lab 'down.ps1')
}
if ($failed.Count -eq 0) { Write-Host "The version set passed on every engine: $($Engines -join ', ')."; exit 0 }
Write-Host "The version set failed on: $($failed -join ', ')."
exit 1
