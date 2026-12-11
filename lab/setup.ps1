# Lab setup. Run once: lab\setup.ps1
# It writes lab\.env with new random passwords and makes the lab certificates in lab\certs.
# Both are gitignored. It prints no secret. Use -Force to replace an existing lab\.env
# (then also run lab\down.ps1 -Wipe, because the old database keeps the old passwords).
param([switch]$Force)
$ErrorActionPreference = 'Stop'
$lab = $PSScriptRoot
$envFile = Join-Path $lab '.env'

function New-Secret([int]$Length = 32) {
    $chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    $bytes = New-Object byte[] $Length
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $out = New-Object System.Text.StringBuilder
    while ($out.Length -lt $Length) {
        $rng.GetBytes($bytes)
        foreach ($b in $bytes) { if ($b -lt 228 -and $out.Length -lt $Length) { [void]$out.Append($chars[$b % 57]) } }
    }
    $out.ToString()
}

if ((Test-Path $envFile) -and -not $Force) {
    Write-Host "lab\.env exists. Kept it. Use -Force to make new passwords."
} else {
    $orthanc = New-Secret
    $lines = @(
        "# Written by lab\setup.ps1. Lab secrets. Gitignored. Never commit or print this file.",
        "POSTGRES_ADMIN_PASSWORD=$(New-Secret)",
        "OIE_DB_PASSWORD=$(New-Secret)",
        "RIS_RW_PASSWORD=$(New-Secret)",
        "MONITOR_RW_PASSWORD=$(New-Secret)",
        "MONITOR_RO_PASSWORD=$(New-Secret)",
        "OIE_ADMIN_PASSWORD=$(New-Secret)",
        "OIE_KEYSTORE_STOREPASS=$(New-Secret)",
        "OIE_KEYSTORE_KEYPASS=$(New-Secret)",
        "ORTHANC_PASSWORD=$orthanc",
        "ORTHANC_BASIC=$([Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("lab:$orthanc")))",
        "GATEWAY_TOKEN=$(New-Secret 48)",
        "LAB_EPOCH=2026-01-05T07:55:00+00:00",
        "LAB_SPEED=120"
    )
    [IO.File]::WriteAllLines($envFile, $lines, (New-Object Text.UTF8Encoding $false))
    Write-Host "Wrote lab\.env with 11 new secrets (not shown)."
}

New-Item -ItemType Directory -Force (Join-Path $lab 'certs'), (Join-Path $lab 'run'), (Join-Path $lab 'logs') | Out-Null
# docker writes progress to stderr. Under 'Stop', Windows PowerShell 5.1 treats that as a failure.
$ErrorActionPreference = 'Continue'
Write-Host "Building the lab's Python image and making the lab certificates..."
docker compose -f (Join-Path $lab 'compose.yaml') --env-file $envFile build ris
if ($LASTEXITCODE -ne 0) { throw "the image build failed" }
docker compose -f (Join-Path $lab 'compose.yaml') --env-file $envFile --profile setup run --rm certs
if ($LASTEXITCODE -ne 0) { throw "making the certificates failed" }
Write-Host "Setup done. Next: lab\up.ps1"
