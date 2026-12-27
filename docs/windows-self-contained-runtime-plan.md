# Windows self-contained runtime plan (V1)

Status: **implementation prototype and CI verification in progress; not release-ready**.

## Product requirement

A Windows learner installs NyxLearn once and launches it normally. No Docker Desktop, Docker Engine, WSL setup, Python installation, Node.js installation, terminal, PowerShell, manual IP, or copied runner token is required. The app starts and supervises its local runner automatically and stops it when the app exits.

This document deliberately does not claim that a self-contained runtime has already been built.

## Current state found in the repository

- Electron is the desktop shell; `main.js` currently opens the generated web app only.
- The runner is a separate Python HTTP service.
- `runner/sandbox.py` currently requires a Docker CLI, a running Docker daemon, and the `nyxlearn-sandbox:local` image.
- `runner/start.ps1` currently requires Docker and Python, then leaves a terminal open.
- The Windows target in `package.json` is currently Electron Builder's `portable` target, not a guided installer.
- The renderer currently needs a manually entered service URL/token for the runner.
- Existing Docker integration tests cover Python, JavaScript, C, and a network-disabled container. These tests do not validate a Windows-native sandbox.

## Phase 0 implementation prototype

The Windows CI workflow now compiles a native probe and is designed to test the selected Windows security primitives and the actual packaged runtimes. The probe is not yet evidence of success; only a green run of the dedicated Windows job can establish that the smoke tests passed.

Pinned x64 candidates are recorded in [`runner/windows/runtime-candidates.json`](../runner/windows/runtime-candidates.json): Python 3.15.3 embeddable, Node.js 26.15.1 LTS, and TinyCC 0.9.27.r1485 from the MSYS2 UCRT64 repository. The published archives total roughly 55 MB before extraction and before Electron itself; TinyCC's package is about 0.55 MB compressed and 1.95 MB installed. Zig 0.17.1 was rejected for this no-capability AppContainer route: its Windows self-path resolution calls `GetFinalPathNameByHandleW`, which returns `ERROR_ACCESS_DENIED` inside the tested AppContainer. TinyCC is a replacement candidate only until the compiler and generated C executable pass CI.

The probe tests, in a no-capability AppContainer, denial of a file outside its workspace, denial of a loopback network connection, omission of a parent-process secret from the child environment, and Job Object termination. The Windows CI run has passed this primitive security test. Python 3.15.3 and Node.js 26.15.1 have also executed and written their expected markers inside the AppContainer. Zig 0.17.1 was blocked because its executable-path resolution calls `GetFinalPathNameByHandleW`, which returns `ERROR_ACCESS_DENIED` inside AppContainer even though opening the file and querying its raw NT object name succeed. The replacement trial uses a pinned TinyCC UCRT64 package with an explicit `-B` private-library directory; C compilation and execution remain unproven until the updated Windows CI job passes. These are compatibility smoke tests, not a complete adversarial security review.

## Decision to validate

For a Windows-only V1, investigate a **native Windows restricted execution host** rather than shipping Docker Desktop or a Linux VM:

1. Keep Electron as the UI.
2. Package the required Python runtime, Node.js runtime, and a C compiler toolchain with the installer. Do not install them system-wide or add them to PATH.
3. Replace the Python/Docker dependency for Windows execution with a small native runner host.
4. Launch each learner program in a restricted Windows AppContainer/lowbox security context, without network capabilities, with explicit filesystem access only to that run's temporary workspace and the packaged read-only runtimes.
5. Place the entire compiler/interpreter process tree in a Windows Job Object with kill-on-close, process-count, memory, CPU, and wall-clock limits. Enforce output caps in the parent runner.
6. Compile C only inside the restricted workspace and execute the resulting binary inside the same restricted boundary.
7. Keep the existing Docker runner for Linux/macOS development and CI until the Windows-native implementation passes its own security and compatibility gates.

**Important:** AppContainer + Job Objects is a candidate architecture, not a proven equivalent to a hardened Linux container. It must not ship as a security boundary until tests demonstrate that submitted code cannot access user files, app secrets, other processes, the network, or persist after termination. If the required isolation cannot be demonstrated, V1 must retain the existing Docker route or explicitly require a supported virtualization feature; do not silently downgrade isolation.

## Minimal runtime payload

| Component | Include? | Purpose |
|---|---:|---|
| Electron application | Yes | UI and lifecycle owner |
| Python embeddable runtime + required standard library | Yes | Python lessons |
| Node.js runtime | Yes | JavaScript lessons |
| TinyCC + its private include/library folder | Candidate | Compile and run the supported C subset |
| Native runner host | Yes | Create restricted processes, enforce limits, collect output |
| SQLite | Reuse Python's SQLite module / existing local data layer | Local lab data; no separate server |
| Docker Desktop / Docker Engine | No | Not required in the proposed Windows-native route |
| WSL2 / Linux VM / Kubernetes | No | Not part of this route |
| Separate Python service installed on host | No | Runner host owns service lifecycle |
| User-installed Python, Node, compiler | No | All required runtimes are app-local |
| PowerShell scripts at runtime | No | Installer and app perform setup |
| Cloud service / internet connection | No | Local execution works offline |

Only ship runtime files actually used by the locked versions of the app. Include third-party notices, licenses, hashes, and a software bill of materials for redistributed runtimes and compiler binaries. Verify each component's redistribution terms before packaging.

## Runtime lifecycle

1. Installer verifies OS architecture and supported Windows build, installs app files and shortcuts, and registers normal uninstall metadata.
2. First launch creates an app-owned data directory with user-only ACLs and initializes a random local IPC secret.
3. Electron starts the runner host as a child process with a private named pipe (preferred) or loopback endpoint bound only to localhost. No secret is printed to a terminal or entered by the learner.
4. Runner reports health and supported runtimes; UI enables Run only after health checks pass.
5. Each run gets a fresh, randomly named workspace with restrictive ACLs. Source input is size-limited and validated before execution.
6. Native host creates the restricted process token/AppContainer and Job Object, starts interpreter/compiler without shell expansion, captures stdout/stderr with hard caps, and enforces a wall-clock deadline.
7. On completion, timeout, cancellation, crash, or app exit, terminate the job, close handles, remove the run workspace, and release temporary resources.
8. On next launch, perform bounded cleanup of stale NyxLearn-owned temporary workspaces only. Never delete unrelated files.
9. Uninstaller stops only NyxLearn-owned processes and removes app binaries. Preserve learner data by default and offer explicit data removal.

## Security requirements (release blockers)

- No network capability for learner processes; test IPv4, IPv6, DNS, localhost, LAN, and outbound connections.
- No access to Documents, Desktop, browser profiles, credentials, environment secrets, app IPC secrets, or unrelated user files.
- No process inspection/injection or access to other users' processes.
- No writable app installation directory; runtime binaries are integrity-checked.
- Fresh workspace per run; no cross-run file persistence.
- Non-shell argument handling; reject unsupported languages and malformed payloads.
- Defaults: 32 KB source, 20 KB combined output, 7-second wall time, bounded memory/CPU/process count, and at most two concurrent runs (final values to be measured on supported hardware).
- Kill the complete process tree on timeout, cancellation, app close, and runner crash.
- Verify symlink/reparse-point handling, path traversal, hard links, race conditions, compiler temp files, and cleanup failures.
- Keep the renderer isolated: no Node integration, context isolation and sandbox enabled; expose only narrow validated IPC methods.
- No learner-controlled LAN mode in the Windows release.

## Installer and app behavior

- Replace the Windows portable-only release target with a signed NSIS installer for V1; retain portable packaging only if it can satisfy the same runtime and cleanup requirements.
- Install runtimes under the app directory; user data and generated files under the user's app-data directory.
- No global PATH edits, no registry changes beyond standard install/uninstall metadata and required app protocol/shortcuts.
- No auto-elevation by default. If any required Windows feature genuinely needs administrator rights, explain it before installation and document the fallback.
- First launch and later launches must be silent apart from ordinary app UI; no console windows.
- Runner startup is idempotent, health-checked, restart-limited, and tied to the app process lifetime.
- On unsupported Windows builds or failed security self-tests, disable code execution with a clear diagnostic; never fall back to unsandboxed execution.

## Implementation phases and acceptance gates

### Phase 0 — Compatibility and redistribution audit
- [x] Pin current x64 runtime candidates and archive hashes in `runner/windows/runtime-candidates.json` (including TinyCC's exact MSYS2 package archive).
- [x] Add a native Windows AppContainer + Job Object smoke-test executable.
- [x] Add a Windows CI job to compile the probe and run the compatibility checks.
- [x] Confirm AppContainer process creation and no-network/no-outside-file restrictions on the Windows CI runner (primitive smoke test passed).
- [x] Confirm packaged Python and Node execute inside that AppContainer.
- [ ] Confirm TinyCC C compilation and execution of the generated C executable inside that AppContainer; the pinned replacement candidate has not passed the compiler test yet.
- [ ] Verify signatures, redistribute licenses, third-party notices, and an SBOM for the exact final runtime payload.
- **Gate:** all three languages execute inside the restricted context on a clean Windows machine with no Docker, WSL, Python, Node, or compiler installed. CI is a necessary gate, not a substitute for a final clean-machine check.

### Phase 1 — Native runner
- Implement restricted token/AppContainer creation, Job Object limits, safe process creation, bounded output, timeout/cancel, workspace ACLs, and deterministic cleanup.
- Add unit, integration, and adversarial tests.
- **Gate:** security tests demonstrate denied filesystem/network/process access and full process-tree termination.

### Phase 2 — Electron integration
- Start/stop runner automatically; use private IPC; remove manual URL/token configuration.
- Add health status, crash recovery, bounded restart policy, and graceful shutdown.
- **Gate:** repeated launch/close/crash cycles leave no runner processes or temporary workspaces.

### Phase 3 — Installer
- Build NSIS installer with app-local runtimes, shortcuts, upgrade behavior, repair behavior, and uninstaller.
- Preserve learner data on upgrade/uninstall by default.
- **Gate:** install, upgrade, repair, uninstall, and reinstall pass on clean Windows VMs.

### Phase 4 — Release verification
- Run all current content, Node, Python, and Docker CI tests where relevant, plus Windows-native runner tests.
- Test Windows 10/11 supported builds, standard user account, offline first launch, low disk space, antivirus interference, non-ASCII Windows username/path, and interrupted install/update.
- Produce signed installer, checksums, SBOM, third-party notices, release notes, and recovery instructions.
- **Gate:** no V1 release until all security and clean-machine gates pass.

## Required test matrix

| Scenario | Expected result |
|---|---|
| Fresh supported Windows install, offline | App opens; packaged local lessons work |
| First code run | Runner starts silently; Python/JS/C execute inside restricted boundary |
| No Docker/WSL/Python/Node on machine | No dependency prompt; app-local runtime works |
| Network attempt from learner program | Denied |
| Read outside run workspace | Denied |
| Infinite loop / excess memory / process spawning | Job terminated within configured limits |
| App closed during execution | Entire learner process tree terminated |
| Runner crashes | UI reports unavailable; bounded restart; no unsafe fallback |
| Upgrade | User progress retained |
| Uninstall | App removed; user data preserved unless explicitly selected |
| Unsupported Windows build | Code runner disabled with a clear explanation |

## Current implementation artifacts

- `runner/windows/native_sandbox_probe.cpp`: native AppContainer/Job Object and packaged-runtime proof harness; the restricted child wrapper captures TinyCC compiler output while keeping compilation inside the same Job Object.
- `runner/windows/CMakeLists.txt`: MSVC build and CTest registration.
- `.github/workflows/build.yml`: `windows-native-sandbox-probe` job on `windows-2022` verifies the AppContainer primitives, stages pinned Python/Node archives, installs the exact TinyCC MSYS2 package by hash and package signature, and invokes the runtime proof.
- `runner/windows/runtime-candidates.json`: version, URL, hash, size, and licensing review metadata.

The current probe is deliberately separate from the production Electron app. It does not yet implement the final per-run service protocol, process broker, installer, crash recovery, upgrade, or uninstall lifecycle.

## V1 completion definition

The one-installer experience is complete only when the installer and clean-machine tests pass. A CI build, a successful compile, or merely bundling runtime files is not sufficient. The existing PR must remain unmerged until the implementation, security review, and release gates are complete.
