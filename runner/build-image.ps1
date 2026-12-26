$ErrorActionPreference = "Stop"
docker info | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop is not running. Start it, then rerun." }
docker build --pull -t nyxlearn-sandbox:local -f runner/Dockerfile runner
if ($LASTEXITCODE -ne 0) { throw "Failed to build NyxLearn sandbox image." }
Write-Host "Built nyxlearn-sandbox:local"
