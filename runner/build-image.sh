#!/usr/bin/env sh
set -eu
docker info >/dev/null
docker build --pull -t nyxlearn-sandbox:local -f runner/Dockerfile runner
printf '%s\n' "Built nyxlearn-sandbox:local"
