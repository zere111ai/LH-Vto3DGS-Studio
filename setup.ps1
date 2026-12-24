# Windows x64, NVIDIA GPU. Use a full Python installation with venv.
param([string]$Python="python", [string]$Tools=(Join-Path $PSScriptRoot "tools"))
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Tools = [IO.Path]::GetFullPath($Tools)
if (!(Test-Path .venv\Scripts\python.exe)) {
    & $Python -m venv .venv
    if ($LASTEXITCODE) { throw "Install full Python 3.11-3.13 (x64) with venv." }
}
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw "Could not install Python dependencies." }

function Install-Archive([string]$Name,[string]$Url,[string]$Digest,[string]$Exe) {
    $Dest = Join-Path $Tools $Name
    if (Test-Path (Join-Path $Dest $Exe)) {
        Write-Host "Using existing $Dest"
        return
    }
    if (Test-Path $Dest) { throw "Incomplete installation at $Dest. Choose a clean tools directory." }
    $Zip = Join-Path $Tools "$Name.zip"
    if (!(Test-Path $Zip) -or (Get-FileHash $Zip).Hash -ne $Digest) {
        & curl.exe -fLsS --retry 3 --output $Zip $Url
        if ($LASTEXITCODE) { throw "Download failed: $Name" }
    }
    if ((Get-FileHash $Zip).Hash -ne $Digest) { throw "SHA256 mismatch: $Name" }
    Expand-Archive -LiteralPath $Zip -DestinationPath $Dest
    if (!(Test-Path (Join-Path $Dest $Exe))) { throw "Missing executable: $Exe" }
}
New-Item -ItemType Directory -Force -Path $Tools | Out-Null
Install-Archive brush 'https://github.com/ArthurBrussee/brush/releases/download/v0.3.0/brush-app-x86_64-pc-windows-msvc.zip' 'b68e3e9cf052d51bf3ee30776fa5a364de7f2ba13b58443128ff797bb7bcfcd6' 'brush_app.exe'
Install-Archive colmap 'https://github.com/colmap/colmap/releases/download/4.2.1/colmap-x64-windows-cuda.zip' 'e9c5cbd84c2ea986d2e970a2473fc2d2e6b34a2cdcf5d3df2765c319a63af881' 'bin\colmap.exe'
Write-Host "Ready. Start with start.cmd. For custom paths set LH_TOOLS in local.cmd."
