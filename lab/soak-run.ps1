# The whole soak in one step: lab\soak-run.ps1
# Wipes the lab's volumes, starts the lab with jcmd access, runs lab\soak.ps1, then stops the lab and keeps its data.
# Before the stop it does two things that cannot be done afterwards:
#   1. it saves every container's log to lab\logs\soak-containers (the stop removes the containers);
#   2. it asks the tracking guard again (lab\driver\tracking.py reads the running engine), so the report can say
#      that tracking was off after the run as well as before it.
# It changes no limit and no Java option. Its own notes go to lab\logs\soak-run.txt.
# Exit code: the soak's own. If the soak passed but a log could not be saved or the guard did not answer "off", 3.
param([double]$Hours = 12, [double]$Speed = 60)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
New-Item -ItemType Directory -Force (Join-Path $lab 'logs') | Out-Null
$notes = Join-Path $lab 'logs\soak-run.txt'
"started $(Get-Date -Format s)" | Out-File $notes -Encoding utf8
function Note([string]$line) { $line | Out-File $notes -Append -Encoding utf8; Write-Host $line }

& (Join-Path $lab 'down.ps1') -Wipe
if ($LASTEXITCODE -ne 0) { Note "the lab could not be stopped and wiped; nothing was started"; exit 99 }
& (Join-Path $lab 'up.ps1') -JcmdAccess
$up = $LASTEXITCODE
Note "up exit $up at $(Get-Date -Format s)"
if ($up -eq 0) {
    & (Join-Path $lab 'soak.ps1') -Hours $Hours -Speed $Speed
    $code = $LASTEXITCODE
    Note "soak exit $code at $(Get-Date -Format s)"
} else { $code = 99 }

# Both steps below need the containers, so they come before the stop, whatever the soak's result was.
& (Join-Path $lab 'save-logs.ps1') -To (Join-Path $lab 'logs\soak-containers')
$logs = $LASTEXITCODE
Note "container logs: save-logs exit $logs"
$answer = & (Join-Path $repo '.venv\Scripts\python.exe') (Join-Path $lab 'driver\tracking.py')
$tracking = $LASTEXITCODE
Note "tracking guard after the run: exit $tracking (0 off, 2 on, 3 unknown). $answer"

& (Join-Path $lab 'down.ps1')
Note "lab stopped at $(Get-Date -Format s), data kept; down exit $LASTEXITCODE; soak exit $code"
if ($code -eq 0 -and ($logs -ne 0 -or $tracking -ne 0)) { Note "The soak passed, but a log was not saved or the guard did not answer off. Exit 3."; exit 3 }
exit $code
