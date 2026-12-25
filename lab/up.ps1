# Start the lab: lab\up.ps1            (the lab's engine, Open Integration Engine 4.7.0)
#                lab\up.ps1 -Engine oie-4.5.2      (version-test target only)
#                lab\up.ps1 -Engine mirth-3.12.0   (version-test target only)
# It checks free memory first (rule 8), starts the containers, waits until they answer,
# and loads the engine's channels. One engine runs at a time. To change engine, run lab\down.ps1 first.
# The two older engines have known flaws. Run them only for the version test, with synthetic data.
# -ChannelsFrom <folder> loads channel exports from that folder. -ExportTo <folder> saves this engine's own exports.
# -OnReject move-on|block is the lab mode for a message its destination rejects. "move-on" (the default, and what
# the engine does by itself) ends it as an error and goes on. "block" sends it again every second with no limit,
# and everything behind it waits.
# -WithoutMonitorParts is for lab\engine-growth.ps1 only: Orders and Results with no copy to the monitor and no
# Outcomes or Stats channel, on wiped volumes. The connection tests do not run in that state.
# -NativeMemoryTracking is for lab\engine-diagnosis.ps1 only: the engine runs with Java native memory tracking on
# (lab\compose.nmt.yaml). The soak and the connection tests do not run in that state.
# -HeapPreTouch is for the cause test of lab\engine-diagnosis.ps1 only, with -NativeMemoryTracking: the heap starts at
# its full size and every page of it is touched at start (lab\compose.pretouch.yaml).
# -JcmdAccess is for the soak: the engine keeps its normal settings and gets one small volume on /tmp, so jcmd from
# the pinned JDK image can force the two collections the engine's rule asks for (lab\compose.jcmd.yaml). Tracking stays off.
# After every import the setup script reads each channel back and checks it is deployed and started.
# Logs: docker compose -f lab\compose.yaml logs <service>
param([ValidateSet('oie-4.7.0', 'oie-4.5.2', 'mirth-3.12.0')][string]$Engine = 'oie-4.7.0', [switch]$SkipMemoryCheck, [switch]$Generate, [string]$ChannelsFrom = '', [string]$ExportTo = '', [ValidateSet('move-on', 'block')][string]$OnReject = 'move-on', [switch]$WithoutMonitorParts, [switch]$NativeMemoryTracking, [switch]$HeapPreTouch, [switch]$JcmdAccess)
$lab = $PSScriptRoot
$repo = Split-Path $lab -Parent
if (-not (Test-Path (Join-Path $lab '.env'))) { Write-Host "No lab\.env. Run lab\setup.ps1 first."; exit 2 }
$freeGb = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
Write-Host "Free memory: $freeGb GB. The lab needs 8 GB free. Close Chrome and Brave before a run."
if ($freeGb -lt 8 -and -not $SkipMemoryCheck) { Write-Host "Less than 8 GB free. Stopped."; exit 3 }
if (Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*imaging-flow-audit*' -and $_.WorkingSet64 -gt 1GB }) {
    Write-Host "A pipeline run looks active. Never run the lab beside it. Stopped."; exit 3
}
$files = @('-f', (Join-Path $lab 'compose.yaml'))
if ($Engine -ne 'oie-4.7.0') { $files += @('-f', (Join-Path $lab "compose.$Engine.yaml")) }
if ($NativeMemoryTracking -and $Engine -ne 'oie-4.7.0') { Write-Host "Native memory tracking is for the main engine only."; exit 2 }
if ($NativeMemoryTracking) { $files += @('-f', (Join-Path $lab 'compose.nmt.yaml')) }
if ($HeapPreTouch -and -not $NativeMemoryTracking) { Write-Host "-HeapPreTouch is for the diagnosis engine only. Use it with -NativeMemoryTracking."; exit 2 }
if ($HeapPreTouch) { $files += @('-f', (Join-Path $lab 'compose.pretouch.yaml')) }
if ($JcmdAccess -and ($NativeMemoryTracking -or $Engine -ne 'oie-4.7.0')) { Write-Host "-JcmdAccess is for the soak on the main engine, without tracking."; exit 2 }
if ($JcmdAccess) { $files += @('-f', (Join-Path $lab 'compose.jcmd.yaml')) }
New-Item -ItemType Directory -Force (Join-Path $lab 'run') | Out-Null
if ($NativeMemoryTracking) { [IO.File]::WriteAllText((Join-Path $lab 'run\nmt'), 'on') } else { Remove-Item (Join-Path $lab 'run\nmt') -ErrorAction SilentlyContinue }
[IO.File]::WriteAllText((Join-Path $lab 'run\engine'), $Engine)
Write-Host "Starting the lab containers with engine $Engine (ports on 127.0.0.1 only)..."
docker compose @files --env-file (Join-Path $lab '.env') up -d --quiet-pull
if ($LASTEXITCODE -ne 0) { Write-Host "docker compose up failed."; exit 1 }
Write-Host "Waiting for the services, then loading the engine channels..."
$configure = @((Join-Path $lab 'engine\configure.py'))
if ($Generate) { $configure += '--generate' }
if ($ChannelsFrom) { $configure += @('--channels-from', $ChannelsFrom) }
if ($ExportTo) { $configure += @('--export-to', $ExportTo) }
if ($OnReject -ne 'move-on') { $configure += @('--on-reject', $OnReject) }
if ($WithoutMonitorParts) { $configure += '--without-monitor-parts' }
& (Join-Path $repo '.venv\Scripts\python.exe') @configure
if ($LASTEXITCODE -ne 0) { Write-Host "The engine setup failed. See the message above."; exit 1 }
Write-Host "The lab is up. Stop it with lab\down.ps1"
