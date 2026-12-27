# Installs Attendance Sync as a Windows service (asked once, with the Windows "allow changes" prompt).
# Copies the service to C:\ProgramData\AttendanceSync\runtime, moves this computer's pairing and
# devices there (prepared by the app, already sealed for this computer), and starts it.
param(
	[Parameter(Mandatory = $true)][string]$Source,
	[string]$Migrate = "",
	[string]$UserData = ""
)
$ErrorActionPreference = "Stop"
$root = Join-Path $env:ProgramData "AttendanceSync"
$runtime = Join-Path $root "runtime"
$data = Join-Path $root "data"
New-Item -ItemType Directory -Force -Path $runtime, $data | Out-Null
$exe = Join-Path $runtime "AttendanceSyncService.exe"

# A running copy is stopped first (its files are replaced).
if (Get-Service -Name "AttendanceSync" -ErrorAction SilentlyContinue) {
	& $exe stop 2>$null | Out-Null
	Start-Sleep -Seconds 2
	& $exe uninstall 2>$null | Out-Null
	Start-Sleep -Seconds 1
}

Copy-Item -Force (Join-Path $Source "bin\node.exe") (Join-Path $runtime "node.exe")
Copy-Item -Force (Join-Path $Source "bin\WinSW-x64.exe") $exe
foreach ($f in "service.js", "core.js", "hikvision.js", "dpapi.js", "version.txt") {
	Copy-Item -Force (Join-Path $Source $f) (Join-Path $runtime $f)
}
Set-Content -Path (Join-Path $root "app-dir.txt") -Value $Source -Encoding UTF8

# This computer's pairing and devices (only when the service has none yet: never overwritten).
if ($Migrate -and (Test-Path $Migrate) -and -not (Test-Path (Join-Path $data "config.json"))) {
	Copy-Item -Force $Migrate (Join-Path $data "config.json")
	foreach ($f in "queue.json", "seen.json") {
		if ($UserData -and (Test-Path (Join-Path $UserData $f))) { Copy-Item -Force (Join-Path $UserData $f) (Join-Path $data $f) }
	}
}

# The window app's key to talk to the service (on this computer only).
$keyFile = Join-Path $root "key.txt"
if (-not (Test-Path $keyFile)) {
	$bytes = New-Object byte[] 24
	[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
	Set-Content -Path $keyFile -Value ([Convert]::ToBase64String($bytes)) -Encoding ASCII
}

@"
<service>
  <id>AttendanceSync</id>
  <name>Attendance Sync</name>
  <description>Pulls punches from the fingerprint devices and sends them to the server (runs with the computer).</description>
  <executable>%BASE%\node.exe</executable>
  <arguments>"%BASE%\service.js"</arguments>
  <workingdirectory>%BASE%</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>false</delayedAutoStart>
  <onfailure action="restart" delay="10 sec"/>
  <onfailure action="restart" delay="30 sec"/>
  <onfailure action="restart" delay="60 sec"/>
  <resetfailure>1 hour</resetfailure>
  <stoptimeout>15 sec</stoptimeout>
  <log mode="roll-by-size"><sizeThreshold>2048</sizeThreshold><keepFiles>3</keepFiles></log>
</service>
"@ | Set-Content -Path (Join-Path $runtime "AttendanceSyncService.xml") -Encoding UTF8

& $exe install | Out-Null
& $exe start | Out-Null
exit 0
