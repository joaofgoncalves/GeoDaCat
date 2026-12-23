# Installs the newest installer from dist\ into a folder with spaces and accents, checks
# that the program works there, updates it while it runs, and uninstalls it.
# Uses its own catalogue folder. Run through pixi: pixi run package-test
#
# On a build machine it tests the installer from dist\ itself. On anyone's own computer it packs
# the same files as a twin with another name and identity, so that an installed GeoDaCat is safe.
param([string]$WorkFolder = (Join-Path ([IO.Path]::GetTempPath()) "GeoDaCat teste é $PID"))

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$uninstallList = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall'
if ($env:CI) {
    $folder, $uninstallKey = "$root\dist", "$uninstallList\{6E0B6B0C-6B1E-4C39-9C63-3B7A2B0C8D51}_is1"
}
else {
    Write-Host 'Packing a twin of the installer for the test'
    & "$PSScriptRoot\build.ps1" -TestCopy
    $folder, $uninstallKey = "$root\build\installer-test", "$uninstallList\{A1C7B1E2-52C7-4E0B-8B0E-0B7E6D0F4C11}_is1"
}
$setup = Get-ChildItem "$folder\GeoDaCat-*-setup.exe" -Exclude '*Client*' | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $setup) { throw "No installer in $folder. Run: pixi run package" }
if (Test-Path $uninstallKey) { throw "$uninstallKey exists already. This test would replace that installation." }

$app = Join-Path $WorkFolder 'Programa'
$data = Join-Path $WorkFolder 'Catálogo'
New-Item -ItemType Directory -Force $WorkFolder | Out-Null
$demo = Join-Path $WorkFolder 'Dados geográficos'
python "$root\scripts\demo_data.py" $demo
$clouds = "$demo clouds"
python "$root\scripts\demo_clouds.py" $clouds
$services = Start-Process python -ArgumentList "`"$root\scripts\demo_services.py`"", '18758' -WindowStyle Hidden -PassThru
$env:GEODACAT_DATA_DIR = $data
$env:GEODACAT_INSTALLER_TEST = '1'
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

# Asked for its path only once, because a process may end at any moment and has none afterwards.
function Get-OurProcesses { Get-Process | Where-Object { ([string]$_.Path).StartsWith($app, 'OrdinalIgnoreCase') } }

# The window is a process of its own, and the only one of ours that has one.
function Open-Window {
    Start-Process "$app\GeoDaCat.exe" # the user clicks the icon again
    for ($i = 0; $i -lt 150; $i++) {
        $shown = Get-OurProcesses | Where-Object MainWindowTitle -like 'GeoDaCat*Geospatial Data Catalogue'
        if ($shown) { return $shown }
        Start-Sleep -Milliseconds 200
    }
    Get-Content "$data\logs\window.log", "$data\logs\launcher.log" -Tail 20 -ErrorAction SilentlyContinue
    throw 'FAILED: the window did not open within 30 seconds'
}

try {
    Step "Install $($setup.Name) into $app"
    Install
    $files = (Get-ChildItem $app -Recurse -File).Count

    Step 'Start in the background'
    Start-Process "$app\GeoDaCat.exe" -ArgumentList '--background'
    $url = Get-Server
    Assert (([uri]$url).Port -ge 18747) 'isolated test port'

    Step "Check the libraries at $url"
    $report = Invoke-RestMethod "$url/api/system" -TimeoutSec 60
    Assert $report.ok "self-check: $($report | ConvertTo-Json -Compress)"
    Assert ((Invoke-WebRequest $url).Content -match 'GeoDaCat') 'the interface is served'

    Step 'Scan a folder: facts, metadata and previews'
    $body = @{ path = $demo } | ConvertTo-Json
    $source = Invoke-RestMethod "$url/api/sources" -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json'
    for ($i = 0; $i -lt 150; $i++) {
        $source = (Invoke-RestMethod "$url/api/sources") | Select-Object -First 1
        if ($source.last_scan.finished_at -and $source.activity -eq 'idle') { break }
        Start-Sleep -Milliseconds 200
    }
    Assert ($source.datasets -eq 8 -and $source.unreadable -eq 1) "8 datasets and 1 unreadable file: $($source | ConvertTo-Json -Compress)"
    Assert ($source.aside -eq 1) 'the plot is recognised as something else than map data'
    $near = '{"query": {"area": {"type": "circle", "lon": -9.14, "lat": 38.75, "radius": 5000}}, "facets": true}'
    $found = Invoke-RestMethod "$url/api/search" -Method Post -Body $near -ContentType 'application/json'
    Assert ($found.total -ge 6 -and $found.hidden -eq 0) "datasets around Lisbon: $($found.total)"
    Assert ((Invoke-RestMethod "$url/api/places?text=evora")[0].country -eq 'PT') 'place names are found'
    $items = (Invoke-RestMethod "$url/api/search" -Method Post -Body '{}' -ContentType 'application/json').items
    Assert (-not ($items | Where-Object preview -ne 'ready')) 'every dataset has a preview'
    $picture = Invoke-WebRequest "$url/api/datasets/$($items[0].uid)/preview"
    Assert ($picture.Headers['Content-Type'] -eq 'image/webp' -and $picture.RawContentLength -gt 1000) 'a preview is a picture'

    $roads = $items | Where-Object name -eq 'Roads'
    $why = (Invoke-RestMethod "$url/api/datasets/$($roads.uid)").theme_why
    Assert ($roads.theme -eq 'Transport' -and $why.because.Count -ge 1) 'a theme with its reason'

    Step 'Show a point cloud in several looks'
    $body = @{ path = $clouds } | ConvertTo-Json
    $second = Invoke-RestMethod "$url/api/sources" -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json'
    foreach ($i in 1..150) {
        $all = (Invoke-RestMethod "$url/api/search" -Method Post -Body '{}' -ContentType 'application/json').items
        if ($all.Count -eq 10 -and -not ($all | Where-Object preview -ne 'ready')) { break }
        Start-Sleep -Milliseconds 200
    }
    $survey = $all | Where-Object name -eq 'Survey_2024'
    $facts = (Invoke-RestMethod "$url/api/datasets/$($survey.uid)").facts
    Assert ("$($facts.looks)" -eq 'colours heights classes side') "looks of a cloud: $($facts.looks)"
    $classes = Invoke-WebRequest "$url/api/datasets/$($survey.uid)/preview?look=classes" -TimeoutSec 60
    Assert ($classes.Headers['Content-Type'] -eq 'image/webp' -and $classes.RawContentLength -gt 5000) 'its classes'
    Invoke-RestMethod "$url/api/sources/$($second.id)" -Method Delete | Out-Null

    Step 'Look into a table and export an image'
    $parcels = $items | Where-Object name -eq 'Parcels'
    $rows = Invoke-RestMethod "$url/api/datasets/$($parcels.uid)/rows?sort=0&descending=true&limit=5"
    Assert ($rows.total -eq 503 -and $rows.rows.Count -eq 5) "rows of the table: $($rows.total)"
    foreach ($format in 'png', 'jpeg', 'webp', 'tiff') {
        $image = Invoke-WebRequest "$url/api/datasets/$($parcels.uid)/image?size=2000&format=$format&dpi=300&title=T%C3%ADtulo&scale_bar=true&north_arrow=true"
        Assert ($image.Headers['Content-Type'] -eq "image/$format" -and $image.RawContentLength -gt 10000) "an image as $format"
    }

    Step 'Look closer on the map, copy a part of the data, ask over STAC'
    $terrain = $items | Where-Object name -eq 'DTM_25m_2021'
    $view = Invoke-RestMethod "$url/api/datasets/$($terrain.uid)/view"
    Assert ($view.looks[0].mode -eq 'relief') 'the terrain can be opened on the map'
    $tile = Invoke-WebRequest "$url/api/datasets/$($terrain.uid)/tiles/10/486/392?bands=1&mode=relief&ramp=land&ranges=0:400"
    Assert ($tile.StatusCode -eq 200 -and $tile.RawContentLength -gt 500) 'a tile of the map'
    $shapes = Invoke-RestMethod "$url/api/datasets/$($parcels.uid)/features?west=-9.4&south=38.6&east=-8.9&north=38.95&pixel=0.0005"
    Assert ($shapes.in_view -eq 503) "shapes on the map: $($shapes.in_view)"
    $part = '{"type":"box","west":-9.16,"south":38.74,"east":-9.12,"north":38.77}'
    $order = Invoke-RestMethod "$url/api/orders" -ContentType 'application/json' -Method Post -Body "{""what"":{""uids"":[""$($terrain.uid)"",""$($parcels.uid)""]},""clip"":$part,""wishes"":{""crs"":""EPSG:32629""}}"
    foreach ($i in 1..60) {
        $order = Invoke-RestMethod "$url/api/orders/$($order.uid)"
        if ($order.state -ne 'running') { break }
        Start-Sleep -Milliseconds 500
    }
    Assert ($order.state -eq 'ready' -and $order.failed.Count -eq 0) "a copy was made: $($order | ConvertTo-Json -Compress)"
    $found = Invoke-RestMethod "$url/stac/search?limit=3"
    Assert ($found.numberMatched -eq 8 -and $found.features.Count -eq 3) "datasets over STAC: $($found.numberMatched)"

    Step 'Make a map of two datasets and export it as PDF and PNG'
    $made = Invoke-RestMethod "$url/api/maps/from-datasets" -ContentType 'application/json' -Method Post -Body "{""what"":{""uids"":[""$($terrain.uid)"",""$($parcels.uid)""]}}"
    $opened = Invoke-RestMethod "$url/api/maps/$($made.uid)"
    Assert ($opened.document.layers.Count -eq 2 -and $opened.document.frames[0].scale -lt 1000000) "a fitted map: $($opened.document.frames[0].scale)"
    $heightLayer = $opened.document.layers | Where-Object kind -eq 'raster'
    Assert ($heightLayer.style.mode -eq 'relief' -and $heightLayer.style.ramp -eq 'land') 'terrain style'
    $opened.document.font = 'IBM Plex Serif'
    Step 'Draw a geographic note and save a personal template'
    $centre = $opened.document.frames[0].centre
    $opened.document.frames[0].notes = @(@{kind='text';text='Field';start=@(($centre[0] + 0.001),($centre[1] + 0.001));end=$centre})
    $layout = @{name='Survey';document=$opened.document} | ConvertTo-Json -Depth 30
    $kept = Invoke-RestMethod "$url/api/maps/layouts" -Method Post -ContentType 'application/json' -Body $layout
    Assert ($kept.changed -eq 1) 'template saved'
    $opened.document.frames[0].grid = @{units='degrees';style='crosses'}
    $opened.document.frames += @{id='locator';role='locator';parent=$opened.document.frames[0].id;centre=@(0,0);scale=10000;box=@{anchor='top-left';dy=16;width=42;height=35}}
    Assert (($opened.document.elements | Where-Object kind -eq 'legend').Count -eq 1) 'a legend, because there are two layers'
    $body = @{document=$opened.document;revision=$opened.revision} | ConvertTo-Json -Depth 30
    $null = Invoke-RestMethod "$url/api/maps/$($made.uid)" -Method Put -ContentType 'application/json' -Body $body
    $showing = Invoke-RestMethod "$url/api/maps/showing/$($terrain.uid)"
    Assert ($showing.Count -eq 1) 'the dataset names its map'
    $project = Invoke-RestMethod "$url/api/projects" -Method Post -ContentType 'application/json' -Body '{"name":"Field work"}'
    $null = Invoke-RestMethod "$url/api/maps/move" -Method Post -ContentType 'application/json' -Body "{""maps"":[""$($made.uid)""],""project"":$($project.id)}"
    Assert ((Invoke-RestMethod "$url/api/projects")[0].maps -eq 1) 'the project holds the map'
    foreach ($format in 'pdf', 'png', 'jpeg', 'tiff', 'svg') {
        $export = Invoke-RestMethod "$url/api/maps/export" -ContentType 'application/json' -Method Post -Body "{""map"":""$($made.uid)"",""wishes"":{""format"":""$format"",""dpi"":96}}"
        foreach ($i in 1..120) {
            $export = Invoke-RestMethod "$url/api/maps/exports/$($export.uid)"
            if ($export.state -ne 'running') { break }
            Start-Sleep -Milliseconds 500
        }
        Assert ($export.state -eq 'ready' -and $export.problems.Count -eq 0) "the map as $format`: $($export | ConvertTo-Json -Compress)"
        $file = Invoke-WebRequest "$url/api/maps/exports/$($export.uid)/file"
        Assert ($file.RawContentLength -gt 10000) "the $format file has content"
        if ($format -eq 'pdf') {
            # Needs Cairo's library by name, which is found only when it was packed in the right place.
            $text = [Text.Encoding]::Latin1.GetString($file.Content)
            Assert ($text.Contains('/DCTDecode')) 'the relief lies in the PDF as a JPEG'
        }
    }

    Step 'Add web services, and print a map with one of their layers'
    foreach ($kind in 'wms', 'wfs') {
        $body = @{ kind = $kind; address = "http://127.0.0.1:18758/$kind" } | ConvertTo-Json
        $service = Invoke-RestMethod "$url/api/online/services" -Method Post -Body $body -ContentType 'application/json'
        foreach ($i in 1..150) {
            $now = (Invoke-RestMethod "$url/api/sources") | Where-Object id -eq $service.id
            if ($now.last_scan.finished_at -and $now.to_read -eq 0 -and $now.activity -eq 'idle') { break }
            Start-Sleep -Milliseconds 200
        }
        Assert ($now.online -and $now.datasets -ge 1 -and $now.unreadable -eq 0) "layers of a ${kind}: $($now | ConvertTo-Json -Compress)"
        $layer = (Invoke-RestMethod "$url/api/online/services/$($service.id)/layers") | Select-Object -First 1
        if ($kind -eq 'wms') {
            $tile = Invoke-WebRequest "$url/api/online/layers/$($layer.uid)/tiles/8/121/98"
            Assert ($tile.StatusCode -eq 200 -and $tile.Headers['Content-Type'] -match '^image/') 'a tile of the service'
        }
        $body = @{ what = @{ uids = @($layer.uid) } } | ConvertTo-Json -Depth 4
        $map = Invoke-RestMethod "$url/api/maps/from-datasets" -Method Post -Body $body -ContentType 'application/json'
        $page = Invoke-RestMethod "$url/api/maps/$($map.uid)"
        $body = @{ document = $page.document; frame = $page.document.frames[0].id; pixels = 600 } | ConvertTo-Json -Depth 40
        $drawn = Invoke-RestMethod "$url/api/maps/draw/frame" -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json'
        Assert ($drawn.image.Length -gt 2000 -and -not $drawn.problems) "a map of the ${kind}: $($drawn.problems | ConvertTo-Json -Compress)"
        Invoke-RestMethod "$url/api/maps/$($page.uid)" -Method Delete | Out-Null
        Invoke-RestMethod "$url/api/sources/$($service.id)" -Method Delete | Out-Null
    }

    Step 'Make the example island'
    $island = Invoke-RestMethod "$url/api/sources/example" -Method Post -TimeoutSec 90
    foreach ($i in 1..300) {
        $now = (Invoke-RestMethod "$url/api/sources") | Where-Object id -eq $island.id
        if ($now.last_scan.finished_at -and $now.to_read -eq 0 -and $now.to_draw -eq 0 -and $now.activity -eq 'idle') { break }
        Start-Sleep -Milliseconds 200
    }
    Assert ($now.datasets -eq 12 -and $now.unreadable -eq 0) "the example island: $($now | ConvertTo-Json -Compress)"
    Invoke-RestMethod "$url/api/sources/$($island.id)" -Method Delete | Out-Null

    Step 'Tag a dataset, back up, and restore'
    $json = @{ ContentType = 'application/json'; Method = 'Post' }
    $change = Invoke-RestMethod "$url/api/tags/change" @json -Body "{""what"":{""uids"":[""$($parcels.uid)""]},""add"":[""kept""]}"
    Assert ($change.changed -eq 1) 'a dataset was tagged'
    $backup = (Invoke-RestMethod "$url/api/backups" -Method Post).backups[0]
    Invoke-RestMethod "$url/api/changes/$($change.undo)/undo" -Method Post | Out-Null
    Assert ((Invoke-RestMethod "$url/api/datasets/$($parcels.uid)").tags.Count -eq 0) 'the tag was taken back'
    Invoke-RestMethod "$url/api/backups/$([uri]::EscapeDataString($backup.name))/restore" -Method Post | Out-Null
    Assert ((Invoke-RestMethod "$url/api/datasets/$($parcels.uid)").tags -contains 'kept') 'the backup brought the tag back'

    Step 'Open to other computers: who is asking, and the client for them'
    $access = Invoke-RestMethod "$url/api/access"
    Assert ($access.is_host -and $access.may_change -and $access.has_client) "access: $($access | ConvertTo-Json -Compress)"
    $network = Invoke-RestMethod "$url/api/network"
    Assert (-not $network.on -and -not $network.running) 'network access is off at first'
    $open = Get-NetTCPConnection -State Listen | Where-Object { $_.OwningProcess -in (Get-OurProcesses).Id }
    Assert (-not ($open | Where-Object LocalAddress -ne '127.0.0.1')) 'nothing listens to the network'
    Invoke-WebRequest "$url/api/client" -OutFile "$WorkFolder\client.exe"
    Assert ((Get-Item "$WorkFolder\client.exe").Length -gt 1MB) 'the client can be downloaded'
    $clientSetup = if ($env:CI) { "$WorkFolder\client.exe" } else { "$folder\GeoDaCat-Client-setup.exe" }
    $scheme = if ($env:CI) { 'geodacat' } else { 'geodacat-test-copy' }
    $clientApp = Join-Path $WorkFolder 'Cliente é'
    Start-Process $clientSetup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', "/DIR=`"$clientApp`"" -Wait
    $command = (Get-Item "HKCU:\Software\Classes\$scheme\shell\open\command").GetValue('')
    Assert ($command -eq "`"$clientApp\GeoDaCat Client.exe`" `"%1`"") "links lead to the client: $command"
    Start-Process "$clientApp\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
    for ($i = 0; $i -lt 50 -and (Test-Path $clientApp); $i++) { Start-Sleep -Milliseconds 200 }
    Assert (-not (Test-Path $clientApp) -and -not (Test-Path "HKCU:\Software\Classes\$scheme")) 'the client leaves nothing behind'

    Step 'End python.exe: it must come back by itself'
    $before = (Invoke-RestMethod "$url/api/health").process_id
    Stop-Process -Id $before -Force
    Start-Sleep -Seconds 1
    $url = Get-Server
    Assert ((Invoke-RestMethod "$url/api/health").process_id -ne $before) 'the server was restarted'
    $all = Invoke-RestMethod "$url/api/search" -Method Post -Body '{}' -ContentType 'application/json'
    Assert ($all.total -eq 8) 'the catalogue survived'

    # A build machine may have no WebView2. The launcher then borrows a window from Edge.
    $engine = 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\ClientState\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
    $hasWindow = [bool](Get-ItemProperty $engine -Name EBWebView -ErrorAction SilentlyContinue)
    if ($hasWindow) {
        Step 'Open the window, ask for it again, and close it'
        $shown = Open-Window
        $null = $shown.Handle # Windows tells the exit code only to those who held the process
        Start-Process "$app\GeoDaCat.exe"
        Start-Sleep -Seconds 2
        Assert (@(Get-OurProcesses | Where-Object MainWindowHandle -ne 0).Count -eq 1) 'asking again opens no second window'
        $null = $shown.CloseMainWindow()
        Assert ($shown.WaitForExit(8000)) 'the window closes'
        Assert ($shown.ExitCode -eq 0) "the window ended well: $($shown.ExitCode)"
        Assert (Test-Path "$data\window.json") 'the window remembers its place'
        Assert ((Invoke-RestMethod "$url/api/health").version) 'the server goes on without a window'
        $null = Open-Window # and stays open for the update
    }

    Step 'Update while it is running'
    Install
    Assert (-not (Get-OurProcesses)) 'the installer ended the running copy'
    Assert (-not (Test-Path "$data\server.json")) 'the state file is removed'
    Assert ((Get-Content "$data\logs\server.log" -Tail 1) -match 'Finished server process') 'the server could finish its work'
    Assert ((Get-ChildItem $app -Recurse -File).Count -eq $files) 'running the program left no files in its folder'

    Step 'End GeoDaCat.exe: the server must not stay behind'
    Start-Process "$app\GeoDaCat.exe" -ArgumentList '--background'
    $null = Get-Server
    $launcher = Get-OurProcesses | Where-Object Name -eq 'GeoDaCat'
    if ($hasWindow) { $null = Open-Window }
    $launcher | Stop-Process -Force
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
catch {
    Get-ChildItem "$data\logs" -ErrorAction SilentlyContinue | ForEach-Object { "== $($_.Name)"; Get-Content $_ -Tail 30 }
    throw
}
finally {
    Stop-Process -Id $services.Id -Force -ErrorAction SilentlyContinue
    Get-OurProcesses | Stop-Process -Force -ErrorAction SilentlyContinue
    foreach ($installed in $app, (Join-Path $WorkFolder 'Cliente é')) {
        if (Test-Path "$installed\unins000.exe") {
            Start-Process "$installed\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait
        }
    }
    Start-Sleep -Milliseconds 500
    Remove-Item $WorkFolder -Recurse -Force -ErrorAction SilentlyContinue
}
