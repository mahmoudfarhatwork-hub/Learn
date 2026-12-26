# NyxLearn local runner and defensive labs

## What it provides

- Real Python, JavaScript, and C execution in a fresh Docker container per run.
- Learner-code containers have no network.
- 128 MB memory, 0.5 CPU, 32-process, 7-second wall-clock, 32 KB input, and 20 KB output limits.
- Read-only input mount, non-root user, read-only root filesystem, dropped Linux capabilities, and no-new-privileges.
- Twelve local defensive API labs backed by real Python handlers and SQLite using synthetic records only.

## Requirements

- Docker Desktop (Windows/macOS) or Docker Engine (Linux), running locally.
- Python 3.10+ to start the companion HTTP service.
- A trusted local machine. The service binds to 127.0.0.1 by default.

## Windows

From the repository root:

\`\`\`powershell
powershell -ExecutionPolicy Bypass -File runner/start.ps1
\`\`\`

Keep the terminal open. Copy the printed runner token into NyxLearn's "تشغيل الكود / المعامل" settings.

## Linux / macOS

\`\`\`sh
sh runner/build-image.sh
python3 runner/server.py
\`\`\`

## Android on the same trusted LAN

Android cannot start Docker on the phone. Run the service on a computer with Docker:

\`\`\`sh
python3 runner/server.py --lan
\`\`\`

Set the app service URL to the computer's LAN address (for example \`http://192.168.1.20:8765\`) and paste the printed token. Use a trusted private network and firewall. Never expose this service to the public Internet.

## API

- \`GET /health\`
- \`POST /run\`: \`{"language":"python|javascript|c","code":"..."}\`
- \`GET /labs/jwt/fixture\`
- \`POST /labs/{id}/attempt\`: \`{"values":["..."]}\`
- \`POST /labs/reset\`

All routes except \`/health\` require \`X-Nyx-Runner-Token\`.

## Security boundary

Docker is a practical local isolation layer, not a guarantee against every container escape or host-kernel vulnerability. Do not use this as a public multi-tenant code execution service. Public deployment needs a separately managed microVM runtime, tenant isolation, monitoring, and security review.

Labs are defensive exercises against local synthetic data. SSRF is mapped to a local fixture. The service issues no outbound requests and does not scan public hosts or other users' devices.
