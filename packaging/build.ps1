# Builds GeoDaCat.exe, gathers all parts in build\app and packs them into dist\.
# Run through pixi: pixi run package
# -AppFolder: where to gather the parts, for example when build\app is in use.
# Signing: set GEODACAT_SIGN to a command that signs the file put in place of {file}, for example
#   signtool sign /sha1 THUMBPRINT /fd sha256 /tr http://timestamp.digicert.com /td sha256 {file}
# Without it nothing is signed. See docs/agents/releases.md.
# -TestCopy: only packs what was gathered before, as a twin that can be installed beside GeoDaCat.
param([switch]$SkipInstaller, [switch]$Fast, [switch]$TestCopy, [string]$AppFolder = 'build\app')

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path $PSScriptRoot
$app = Join-Path $root $AppFolder
$dist = Join-Path $root 'dist'
Set-Location $root

$version = (Select-String -Path server\geodacat\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
Write-Host "GeoDaCat $version"

function Add-Signature([string[]]$files) {
    if (-not $env:GEODACAT_SIGN) { return }
    foreach ($file in $files) {
        cmd /c $env:GEODACAT_SIGN.Replace('{file}', "`"$file`"")
        if ($LASTEXITCODE) { throw "Signing $file failed ($LASTEXITCODE)." }
    }
}

function Build-Installer($script, $more) {
    $iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) { throw 'Inno Setup 6 was not found. Install it with: winget install JRSoftware.InnoSetup' }
    & $iscc /Qp "/DVersion=$version" @more "packaging\$script.iss"
}

if ($TestCopy) {
    if (-not (Test-Path "$app\GeoDaCat.exe")) { throw "Nothing in $AppFolder. Run: pixi run package" }
    if (-not (Test-Path build\pictures)) { python scripts\make_icons.py pictures }
    Build-Installer client @('/DTestCopy', '/DOutput=..\build\installer-test')
    Build-Installer geodacat @('/DTestCopy', '/DCompressionMethod=zip/1', "/DAppFolder=$AppFolder")
    return
}

if (Get-Process GeoDaCat -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$app\*" }) {
    throw "GeoDaCat is running from $AppFolder. Quit it from its icon in the taskbar tray first, or use -AppFolder build\other."
}

Write-Host '1/5 Web interface'
Push-Location web
if (-not (Test-Path node_modules)) { npm ci --no-audit --no-fund }
npm run --silent build
Pop-Location

Write-Host '2/5 GeoDaCat.exe and GeoDaCat Client'
if (Test-Path $app) { Remove-Item $app -Recurse -Force }
New-Item -ItemType Directory -Force $app, $dist | Out-Null
$env:CGO_ENABLED = '0'
Push-Location native
go tool go-winres make --arch amd64 --product-version $version --file-version $version
go build -trimpath -ldflags "-H=windowsgui -s -w" -o "$app\GeoDaCat.exe" .
$client = Join-Path $root 'build\client'
if (Test-Path $client) { Remove-Item $client -Recurse -Force }
New-Item -ItemType Directory -Force $client | Out-Null
Set-Location client
go tool go-winres make --arch amd64 --product-version $version --file-version $version
go build -trimpath -ldflags "-H=windowsgui -s -w" -o "$client\GeoDaCat Client.exe" .
Copy-Item "$root\LICENSE" $client
Get-Content "$(go env GOROOT)\LICENSE", "$(go list -m -f '{{.Dir}}' golang.org/x/sys)\LICENSE" | Set-Content "$client\THIRD-PARTY.txt"
Pop-Location

Add-Signature "$app\GeoDaCat.exe", "$client\GeoDaCat Client.exe"

Write-Host '3/5 Runtime'
pixi install --frozen -e runtime --no-progress
$runtime = Join-Path $root '.pixi\envs\runtime'
# Files for developers, and parts of Python and Tcl that GeoDaCat never uses.
$skipFolders = @(
    'conda-meta', 'include', 'Tools', 'Scripts', 'tcl', 'etc', 'Menu', 'man',
    'Library\include', 'Library\lib\cmake', 'Library\lib\pkgconfig', 'Library\lib\tcl8.6', 'Library\lib\tk8.6',
    'Library\cmake', 'Library\mingw-w64', 'Library\share\doc', 'Library\share\man', 'Library\share\info',
    'Library\share\bash-completion', 'Library\share\icu',
    # Cairo draws with the fonts of Windows (`standins` below are for Linux) and needs no GLib (LEFT_OUT in scripts\third_party.py).
    'fonts', 'Library\share\gir-1.0', 'Library\share\glib-2.0', 'Library\lib\girepository-1.0', 'Library\lib\glib-2.0', 'Library\share\locale',
    'Lib\test', 'Lib\idlelib', 'Lib\tkinter', 'Lib\turtledemo', 'Lib\ensurepip', 'Lib\pydoc_data'
) | ForEach-Object { Join-Path $runtime $_ }
$skipFiles = '*.lib', '*.pdb', '*.a', '*.pyc', 'lzo2.dll', 'tcl86t.dll', 'tk86t.dll', '_tkinter.pyd',
    'cairo-gobject.dll', 'cairo-script-interpreter.dll', 'glib-2.0-*.dll', 'gio-2.0-*.dll', 'gobject-2.0-*.dll',
    'gmodule-2.0-*.dll', 'gthread-2.0-*.dll', 'girepository-2.0-*.dll', 'gspawn-*.exe'
$PSNativeCommandUseErrorActionPreference = $false
robocopy $runtime "$app\runtime" /E /MT:16 /NFL /NDL /NJH /NJS /NP /XD @skipFolders '__pycache__' /XF @skipFiles | Out-Null
if ($LASTEXITCODE -ge 8) { throw "Copying the runtime failed ($LASTEXITCODE)." }
robocopy server\geodacat "$app\server\geodacat" /E /NFL /NDL /NJH /NJS /NP /XD '__pycache__' 'standins' | Out-Null
robocopy web\dist "$app\web" /E /NFL /NDL /NJH /NJS /NP | Out-Null
$PSNativeCommandUseErrorActionPreference = $true
Copy-Item LICENSE, aidecl.json $app
# The installer as a whole is under GPL-3.0 (ADR 7). The setup program shows this text.
Get-Content packaging\INSTALLER-LICENCE.txt, packaging\GPL-3.0.txt | Set-Content "$app\LICENCE-INSTALLER.txt" -Encoding utf8BOM
# Compiled once here: the installed program never writes into its own folder.
python -m compileall -q -j 0 --invalidation-mode unchecked-hash "$app\runtime\Lib" "$app\server"

Write-Host '4/5 Licences'
python scripts\third_party.py $runtime "$app\licenses"

$size = (Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum)
Write-Host ('    {0:N0} MB in {1:N0} files' -f ($size.Sum / 1MB), $size.Count)
if ($SkipInstaller) { return }

Write-Host '5/5 Installer'
python scripts\make_icons.py pictures
# Carried inside, so that other computers can get it from the catalogue itself.
Build-Installer client @("/DOutput=..\$AppFolder\client")
Add-Signature (Get-ChildItem "$app\client" -Filter *.exe).FullName
$compression = if ($Fast) { 'zip/1' } else { 'lzma2/max' }
Build-Installer geodacat @("/DCompressionMethod=$compression", "/DAppFolder=$AppFolder")
Add-Signature (Get-ChildItem $dist -Filter "*$version*.exe").FullName
Get-ChildItem $dist -Filter "*$version*.exe" | ForEach-Object { Write-Host ('    {0}: {1:N0} MB' -f $_.Name, ($_.Length / 1MB)) }
