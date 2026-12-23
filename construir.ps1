param([string[]]$Solo, [switch]$SinInstalador)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$h = "$PSScriptRoot\herramientas"
$tmp = "$PSScriptRoot\descargas"
$env:UV_PYTHON_INSTALL_DIR = "$tmp\python"
$env:UV_CACHE_DIR = "$tmp\uv"
New-Item -ItemType Directory -Force $h, $tmp | Out-Null

function Remove-Tree([string[]]$paths) { $paths | Where-Object { Test-Path $_ } | ForEach-Object { Remove-Item -Recurse -Force $_ } }
function Assert-Ok($what) { if ($LASTEXITCODE) { throw "fallo: $what" } }
function Install-Python($version, $name) {
  uv python install --no-bin --no-registry $version; Assert-Ok "descargar Python $version"
  $from = Split-Path (uv python find $version --managed-python)
  Remove-Tree "$h\$name"
  Copy-Item -Recurse $from "$h\$name"
  Remove-Tree ('tcl', 'include', 'libs', 'Lib\tkinter', 'Lib\idlelib', 'Lib\turtledemo', 'Lib\ensurepip', 'Lib\lib2to3' | ForEach-Object { "$h\$name\$_" })
}
function Install-Packages($name, $python, [string[]]$packages) {
  Remove-Tree "$h\$name\paquetes"
  uv pip install --target "$h\$name\paquetes" --python "$h\$python\python.exe" -c "$PSScriptRoot\versiones\$name.txt" $packages; Assert-Ok "instalar $name"
  Remove-Tree "$h\$name\paquetes\bin"
}
function Get-Verified($urls, $file, $sha256) {
  foreach ($url in $urls) {
    try { Invoke-WebRequest -UseBasicParsing -UserAgent 'curl' $url -OutFile "$tmp\$file"; break } catch { if ($url -eq @($urls)[-1]) { throw } }
  }
  if ((Get-FileHash "$tmp\$file").Hash -ne $sha256) { throw "$file no coincide con su suma SHA-256" }
}
function Expand-Into($file, $dest) {
  Remove-Tree "$tmp\x", $dest
  Expand-Archive "$tmp\$file" "$tmp\x"
  New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
  Move-Item (Get-ChildItem "$tmp\x" -Directory | Select-Object -First 1).FullName $dest
}
function Expand-Tar($file, $dest) {
  Remove-Tree $dest
  New-Item -ItemType Directory -Force $dest | Out-Null
  & "$env:SystemRoot\System32\tar.exe" -xzf "$tmp\$file" -C $dest; Assert-Ok "descomprimir $file"
}
function Edit-File($path, $old, $new) {
  $text = [IO.File]::ReadAllText($path)
  if (-not $text.Contains($old)) { throw "$path cambio: ya no contiene '$old'" }
  [IO.File]::WriteAllText($path, $text.Replace($old, $new))
}

$pasos = [ordered]@{
  'Python'       = { Install-Python 3.11.18 python311; Install-Python 3.14.11 python314 }
  'Sherlock'     = { Install-Packages sherlock python311 'sherlock-project' }
  'Maigret'      = { Install-Packages maigret python311 'maigret' }
  'Holehe'       = { Install-Packages holehe python311 'holehe', 'socksio' }
  'User Scanner' = {
    Install-Packages user-scanner python311 'httpx[http2]<0.29', 'socksio', 'colorama'
    uv pip install --no-deps --target "$h\user-scanner\paquetes" --python "$h\python311\python.exe" 'user-scanner==1.5.2.7'; Assert-Ok 'instalar user-scanner'
    Remove-Tree "$h\user-scanner\paquetes\bin"
  }
  'theHarvester' = {
    Install-Packages theharvester python314 'theHarvester @ https://github.com/laramies/theHarvester/archive/refs/tags/4.11.1.zip'
    Remove-Tree "$h\theharvester\paquetes\playwright\driver"
    Invoke-WebRequest -UseBasicParsing 'https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt' -OutFile "$h\theharvester\LICENSE"
    Remove-Item "$h\theharvester\paquetes\ujson.*.pyd"
    Set-Content "$h\theharvester\paquetes\ujson.py" 'from json import *'
  }
  'SpiderFoot'   = {
    $c = '0f815a203afebf05c98b605dba5cf0475a0ee5fd'
    Invoke-WebRequest -UseBasicParsing "https://github.com/smicallef/spiderfoot/archive/$c.zip" -OutFile "$tmp\spiderfoot.zip"
    Expand-Into 'spiderfoot.zip' "$h\spiderfoot\src"
    Install-Packages spiderfoot python311 '-r', "$h\spiderfoot\src\requirements.txt"
    Edit-File "$h\spiderfoot\src\sf.py" "'_fetchtimeout': 5," "'_fetchtimeout': 15,"
  }
  'Recon-ng'     = {
    $c = '32b08fe7b6993ca1f2d8f76ba8f5d23c7f34a11d'
    Invoke-WebRequest -UseBasicParsing "https://github.com/lanmaster53/recon-ng/archive/$c.zip" -OutFile "$tmp\recon-ng.zip"
    Expand-Into 'recon-ng.zip' "$h\recon-ng\src"
    Install-Packages recon-ng python311 '-r', "$h\recon-ng\src\REQUIREMENTS", 'pyreadline3', 'PySocks'
    $base = "$h\recon-ng\src\recon\core\base.py"
    Edit-File $base "os.path.sep.join(path.split(os.path.sep)[:-1])" "os.path.dirname(path)"
    Edit-File $base "def _load_module(self, dirpath, filename):" "def _load_module(self, dirpath, filename):`n        dirpath = dirpath.replace(os.path.sep, '/')"
    $antes = $env:USERPROFILE, $env:PYTHONPATH
    try {
      $env:USERPROFILE = "$PSScriptRoot\datos"; $env:PYTHONPATH = "$h\recon-ng\paquetes"
      New-Item -ItemType Directory -Force $env:USERPROFILE | Out-Null
      foreach ($m in 'recon/profiles-profiles/profiler', 'recon/domains-contacts/whois_pocs') {
        & "$h\python311\python.exe" -X utf8 "$h\recon-ng\src\recon-cli" --no-analytics --no-version -C "marketplace install $m" | Out-Null
        if (-not (Test-Path "$PSScriptRoot\datos\.recon-ng\modules\$m.py")) { throw "no se pudo descargar el modulo $m" }
      }
    } finally { $env:USERPROFILE, $env:PYTHONPATH = $antes }
  }
  'PhoneInfoga'  = {
    Get-Verified 'https://github.com/sundowndev/phoneinfoga/releases/download/v2.11.0/phoneinfoga_Windows_x86_64.tar.gz' 'phoneinfoga.tar.gz' '86cb62fb67221201feb414a21b2b2c3e18017884c581a826e8c4bf92ba3b8531'
    Expand-Tar 'phoneinfoga.tar.gz' "$h\phoneinfoga"
  }
  'ExifTool'     = {
    $v = (Invoke-WebRequest -UseBasicParsing 'https://exiftool.org/ver.txt').Content.Trim()
    $sumas = (Invoke-WebRequest -UseBasicParsing 'https://exiftool.org/checksums.txt').Content
    $f = "exiftool-${v}_64.zip"
    if ($sumas -notmatch "SHA2-256\($([regex]::Escape($f))\)= (\w+)") { throw "exiftool.org no publica la suma de $f" }
    Get-Verified "https://downloads.sourceforge.net/project/exiftool/$f" $f $Matches[1]
    Expand-Into $f "$h\exiftool"
    Move-Item "$h\exiftool\exiftool(-k).exe" "$h\exiftool\exiftool.exe"
  }
  'Tor'          = {
    $f = 'tor-expert-bundle-windows-x86_64-16.0.4.tar.gz'
    Get-Verified "https://dist.torproject.org/torbrowser/16.0.4/$f", "https://archive.torproject.org/tor-package-archive/torbrowser/16.0.4/$f" $f 'a604c095282582fb7a466a47c945715f0ea148cbe8bbfe71a070970c702dbbd9'
    Expand-Tar $f "$h\tor"
    Remove-Tree "$h\tor\tor\pluggable_transports"
  }
}

$fallos = @()
foreach ($p in $pasos.GetEnumerator()) {
  if ($Solo -and $Solo -notcontains $p.Key) { continue }
  Write-Host "`n=== $($p.Key)"
  try { & $p.Value } catch { Write-Host "FALLO: $_"; $fallos += $p.Key }
}
Remove-Tree $tmp
if ($fallos) { Write-Host "`nNo se instalaron: $($fallos -join ', ')"; exit 1 }
if ($SinInstalador) { Write-Host "`nHerramientas listas en $h"; exit 0 }

$makensis = @("${env:ProgramFiles(x86)}\NSIS\makensis.exe") + @(Get-ChildItem "$env:LOCALAPPDATA\electron-builder\Cache\nsis\nsis-*\Bin\makensis.exe" -ErrorAction SilentlyContinue).FullName |
  Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $makensis) { throw 'Falta NSIS: winget install NSIS.NSIS' }
New-Item -ItemType Directory -Force "$PSScriptRoot\salida" | Out-Null
& $makensis /V2 /INPUTCHARSET UTF8 "$PSScriptRoot\instalador.nsi"; Assert-Ok 'crear el instalador'
$exe = Get-Item "$PSScriptRoot\salida\OSINT-Search-instalador.exe"
Write-Host "`nListo: $($exe.FullName) ($([math]::Round($exe.Length / 1MB)) MB)"
