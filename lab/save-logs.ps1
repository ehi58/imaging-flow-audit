# Keep each lab container's log: lab\save-logs.ps1 -To lab\logs\some-folder
# Run it while the containers still exist. lab\down.ps1 removes them, and their logs go with them.
# It reads only. The logs stay on this machine (lab\logs is not in the repo).
param([Parameter(Mandatory = $true)][string]$To, [string]$Project = 'imaging-lab')
New-Item -ItemType Directory -Force $To | Out-Null
$names = @(docker ps -a --filter "label=com.docker.compose.project=$Project" --format '{{.Names}}')
if ($names.Count -eq 0) { Write-Host "No lab containers were found. No logs were saved."; exit 1 }
$failed = 0
foreach ($name in $names) {
    $file = Join-Path $To "$name.log"
    # cmd does the redirect, so a container's error output lands in the file and not in PowerShell's error stream.
    cmd /c "docker logs --timestamps $name > `"$file`" 2>&1"
    if ($LASTEXITCODE -ne 0) { $failed++; Write-Host "The log of $name could not be read." }
}
Write-Host "Logs of $($names.Count - $failed) of $($names.Count) lab containers saved to $To"
if ($failed -gt 0) { exit 1 }
exit 0
