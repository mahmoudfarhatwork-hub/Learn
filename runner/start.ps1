$ErrorActionPreference = "Stop"
docker info | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop is not running. Start it first." }
docker image inspect nyxlearn-sandbox:local *> $null
if ($LASTEXITCODE -ne 0) { & "$PSScriptRoot\build-image.ps1" }
python "$PSScriptRoot\server.py"
