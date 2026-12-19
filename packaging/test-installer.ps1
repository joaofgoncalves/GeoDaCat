# Installs the newest installer from dist\ into a folder with spaces and accents, checks
# that the program works there, updates it while it runs, and uninstalls it.
# Uses its own catalogue folder. Run through pixi: pixi run package-test
param([string]$WorkFolder = (Join-Path ([IO.Path]::GetTempPath()) "GeoDaCat teste é $PID"))

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$setup = Get-ChildItem "$root\dist\GeoDaCat-*-setup.exe" | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $setup) { throw 'No installer in dist\. Run: pixi run package' }

$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0B6B0C-6B1E-4C39-9C63-3B7A2B0C8D51}_is1'
if (Test-Path $uninstallKey) { throw 'GeoDaCat is installed for this user. Uninstall it first; this test would replace it.' }

$app = Join-Path $WorkFolder 'Programa'
$data = Join-Path $WorkFolder 'Catálogo'
$env:GEODACAT_DATA_DIR = $data
# What another GIS program might have left in the user's settings. GeoDaCat must ignore it.
$env:PROJ_LIB = 'C:\does-not-exist'
$env:PYTHONHOME = 'C:\does-not-exist'

function Step($text) { Write-Host "- $text" }
function Assert($condition, $message) { if (-not $condition) { throw "FAILED: $message" } }

function Install {
    $log = Join-Path $WorkFolder 'setup.log'
    $arguments = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', '/TASKS=""', "/DIR=`"$app`"", "/LOG=`"$log`""
    $done = Start-Process $setup.FullName -ArgumentList $arguments -Wait -PassThru
    if ($done.ExitCode -ne 0) { Get-Content $log -Tail 20; throw "FAILED: the installer returned $($done.ExitCode)" }
}

function Get-Server {
    $state = Join-Path $data 'server.json'
    for ($i = 0; $i -lt 150; $i++) {
        if (Test-Path $state) {
            try { return (Get-Content $state -Raw | ConvertFrom-Json).url } catch { }
        }
        Start-Sleep -Milliseconds 200
    }
    Get-ChildItem "$data\logs" -ErrorAction SilentlyContinue | ForEach-Object { "== $($_.Name)"; Get-Content $_ -Tail 20 }
    throw 'FAILED: the server did not start within 30 seconds'
}

function Get-OurProcesses { Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($app, 'OrdinalIgnoreCase') } }

New-Item -ItemType Directory -Force $WorkFolder | Out-Null
try {
    Step "Install $($setup.Name) into $app"
    Install
    $files = (Get-ChildItem $app -Recurse -File).Count

    Step 'Start in the background'
    Start-Process "$app\GeoDaCat.exe" -ArgumentList '--background'
    $url = Get-Server

    Step "Check the libraries at $url"
    $report = Invoke-RestMethod "$url/api/system" -TimeoutSec 60
    Assert $report.ok "self-check: $($report | ConvertTo-Json -Compress)"
    Assert ((Invoke-WebRequest $url).Content -match 'GeoDaCat') 'the interface is served'

    Step 'End python.exe: it must come back by itself'
    $before = (Invoke-RestMethod "$url/api/health").process_id
    Stop-Process -Id $before -Force
    Start-Sleep -Seconds 1
    $url = Get-Server
    Assert ((Invoke-RestMethod "$url/api/health").process_id -ne $before) 'the server was restarted'

    Step 'Update while it is running'
    Install
    Assert (-not (Get-OurProcesses)) 'the installer ended the running copy'
    Assert (-not (Test-Path "$data\server.json")) 'the state file is removed'
    Assert ((Get-Content "$data\logs\server.log" -Tail 1) -match 'Finished server process') 'the server could finish its work'
    Assert ((Get-ChildItem $app -Recurse -File).Count -eq $files) 'running the program left no files in its folder'

    Step 'End GeoDaCat.exe: the server must not stay behind'
    Start-Process "$app\GeoDaCat.exe" -ArgumentList '--background'
    $null = Get-Server
    Get-OurProcesses | Where-Object Name -eq 'GeoDaCat' | Stop-Process -Force
    Start-Sleep -Seconds 2
    Assert (-not (Get-OurProcesses)) 'no process stays behind after a crash'

    Step 'Uninstall'
    Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
    for ($i = 0; $i -lt 50 -and (Test-Path $app); $i++) { Start-Sleep -Milliseconds 200 }
    Assert (-not (Test-Path $app)) 'the program folder is gone'
    Assert (-not (Test-Path $uninstallKey)) 'the Windows app list entry is gone'
    Assert (Test-Path "$data\logs") 'the catalogue folder is kept'
    Write-Host 'Installer test passed.'
}
finally {
    Get-OurProcesses | Stop-Process -Force -ErrorAction SilentlyContinue
    if (Test-Path "$app\unins000.exe") {
        Start-Process "$app\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait
    }
    Start-Sleep -Milliseconds 500
    Remove-Item $WorkFolder -Recurse -Force -ErrorAction SilentlyContinue
}
