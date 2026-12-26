# NyxLearn — Baseline Quality Review

## Scope inspected

Reviewed the uploaded project archive and the separate `NyxLearn.html` file. The standalone HTML matched the generated `web/index.html` byte-for-byte before these changes. The archive contains the source template, eight course source files, a Python build script, a generated web app, a minimal Supabase schema, Electron/Capacitor configuration, and one GitHub Actions workflow.

## Baseline inventory

- 115 generated learning steps across 11 tracks.
- 159 quiz questions.
- 12 browser-only lab simulators.
- 7 course files using the shared `COURSE` structure plus 4 numbered Python course parts (11 source files total).

## Changes in this PR

- Reworked the build script into testable functions with source validation and clearer errors.
- Added a numbered Python-part loader that verifies continuous part numbers and lesson IDs before including all 28 Python lessons.
- Added automated tests for content counts, IDs, quiz-answer bounds, lab references, output reproducibility, Python-part inclusion, and the PR checkout reference.
- Added Node-based browser-script smoke tests for loading, HTML escaping, lab simulations, completion state, and Supabase sync request behavior.
- Fixed the all-steps-completed state so the learner sees a completion screen rather than being stranded on the last step.
- Improved keyboard focus visibility and minimum control height.
- Made Supabase upsert conflict handling explicit (`on_conflict=user_id`), scoped progress reads to the authenticated `user_id` in addition to RLS, validated the URL/auth response, surfaced provider errors, cleared the password field, and stopped persisting the email address.
- Added project setup, privacy, and release limitations to the README.

## Defects found during the PR re-review
- **GitHub Actions runtime deprecation:** CI emitted warnings because the Python and Node setup actions still targeted Node 20. The workflow now uses the current Node 24-compatible v7 releases, with a regression test for all six action references.

1. **GitHub Actions checkout:** the failed run attempted to fetch the PR's synthetic merge SHA, which GitHub could not resolve from the remote. The three jobs now initialize the checkout directory with Git's native SHA-256 object format before fetching the PR source branch or pushed branch. The original failure was caused by the server repository using SHA-256 object IDs while the default `actions/checkout` initialization used SHA-1; passing a 64-character SHA or merely changing the ref name could not fix that algorithm mismatch.
2. **Python curriculum build:** the builder referenced a non-existent `Python_Interactive_Course.html`, while the repository contains `Part01` through `Part04`. The build now loads all four parts in numeric order and rejects missing parts or non-contiguous lesson IDs.
3. **Supabase progress isolation:** progress reads now include an explicit authenticated-user filter as defense in depth, while retaining the RLS policies as the security boundary.

## Important product/security boundaries

1. The 12 security labs are intentional browser simulations, not real scanners or an execution sandbox.
2. There is no safe execution engine for learner-submitted Python/C/JavaScript code yet. Do not describe the current app as having a real code runner.
3. The Supabase publishable/anon key may be present in browser code. A `service_role` key must never be placed there. RLS and user-ownership policies are mandatory.
4. Local progress depends on browser storage. Clearing site data can erase local-only progress; account sync must be configured and tested before promising cross-device durability.
5. Packaging workflows do not establish that a release is signed, store-ready, or field-tested.

## Remaining verification

- Run the real GitHub Actions Windows and Android jobs after pushing this branch.
- Test the web app in current Chromium, Firefox, and mobile browsers.
- Test Supabase against a disposable project with two separate test accounts to verify isolation and conflict behavior.
- Test Windows portable output on a clean Windows machine and Android APK on a physical device/emulator.
- Review all lesson content for accuracy, duplication, spelling, and progression before calling the curriculum complete.
- Plan a separately reviewed, isolated execution environment before adding any user-submitted code runner.

## Verification status after re-review

- The recorded GitHub Actions run `51950163935` failed during `actions/checkout` before the build or tests began; the log identifies an unavailable synthetic PR merge SHA.
- Regression tests have been added for the three checkout references, the 28 Python lessons / 84 Python quiz questions, and the authenticated-user progress filter.
- These new tests and the Windows / Android builds still require a fresh GitHub Actions run. Do not treat the added tests as passed until that run completes.
- A committed npm lockfile and dependency audit remain outstanding, so CI dependency installation is not yet reproducible.
- Live Windows and Android launches, multi-account Supabase isolation, and browser compatibility tests remain unverified.


## Curriculum improvement — phase 1

- Added eight track-end scenario checkpoints: Linux, Bash, HTML, JavaScript, Python, C, security tools, and application vulnerabilities.
- Added 24 scored, scenario-based questions. The total generated inventory is now **123 learning steps and 183 quiz questions**, with the 12 existing browser-only simulations unchanged.
- Correct-answer positions are now deterministically balanced across the available option positions for each question length. This removes the strong first-option answer-position pattern without changing the text of the source question or its correct meaning.
- The quiz now gives per-question feedback for correct, incorrect, and unanswered items, including the correct option and explanation. Feedback is announced through a polite status region for assistive technology.
- Regression tests cover the eight checkpoint IDs, the 24-question addition, balanced answer positions, and the learner feedback path.

### Limits that remain

- The new checkpoints are scenario-based multiple-choice assessments, not code execution or independently graded practical work.
- Existing task checkboxes are still learner-confirmed; the application does not collect or grade submitted files or code.
- The HTML/CSS track still needs a complete CSS and responsive-layout curriculum. Linux, C, Bash, JavaScript, and security-tool tracks still need deeper projects and practice.
- The 12 security activities remain browser-only simulations, not real vulnerable applications or scanners.


## Curriculum improvement — phase 2: CSS

- Added a complete eight-lesson CSS foundation: selectors and cascade; box model; display/position/overflow; units, variables and typography; Flexbox; Grid; responsive/mobile-first design; and accessibility, focus, reduced motion, and print styles.
- Added executable CSS snippets and at least three hands-on learner tasks per lesson.
- Added a three-question scenario assessment for CSS.
- Updated the generated curriculum target to **132 learning steps and 194 quiz questions**, including 9 track checkpoints and 27 scenario questions. The 12 browser-only security simulations remain unchanged.
- Added regression coverage for CSS lesson IDs, count, code samples, task coverage, assessment count, and app inventory.

### Remaining curriculum work

- CSS is now introduced, but the wider HTML/CSS path still needs a project that integrates forms, semantics, responsive layout, and accessibility.
- Existing task checkboxes remain self-attested; the platform does not execute submitted CSS or grade a project artifact.
- Deeper projects are still needed for Linux, C, Bash, JavaScript, Python, and security tools.


## Curriculum improvement — phase 3: executable examples and platform accuracy

- Replaced the commented-out Python HTTP sample with a self-contained, runnable loopback HTTP/JSON demonstration using a timeout and guaranteed server shutdown.
- Made the SQLite example repeat-safe using a UNIQUE constraint and parameterized `INSERT OR IGNORE` in a dedicated demo database.
- Replaced the commented Pandas outline with an executable optional-dependency example that works from local sample data or `grades.csv`, handles non-numeric/missing values, and computes a mean only when valid values exist.
- Hardened the map-coordinate function: it validates finite coordinates, non-zero geographic ranges, integer Canvas dimensions, and in-range points. Tests cover corners, center, and invalid inputs.
- Corrected Linux service examples to account for `ssh.service` versus `sshd.service`; package examples now show read-only update queries for Debian/Ubuntu, Fedora, and Arch instead of running an Ubuntu-only command in a cross-distro lesson.
- Corrected a misplaced Bash conditional explanation in the loops lesson.
- Added automated Python tests that compile and execute the revised HTTP, SQLite, and map examples, including repeat-run and boundary checks.


## Local execution and defensive labs — current implementation (December 26, 2026)

### Code runner

- Added a companion HTTP service in \`runner/server.py\`, bound to loopback by default and protected by a randomly generated session token.
- Added Docker execution for Python, JavaScript, and C. Every execution launches a new container; code is not passed to host \`eval\` or executed by the web page.
- Container settings include disabled networking, 128 MB memory, 0.5 CPU, 32-process limit, read-only root filesystem, read-only source mount, non-root UID, dropped capabilities, and no-new-privileges.
- Input is capped at 32 KB, execution at 7 seconds, output at 20 KB, and concurrent executions at two.
- Docker integration tests cover all three languages and a network-block check. Unit tests cover supported-language validation, blank/oversize code rejection, and security flags.

### Twelve defensive API labs

- Replaced the browser-side regular-expression callbacks with HTTP calls to the local companion service.
- The API invokes Python handlers backed by a temporary SQLite database containing synthetic invoice/product data.
- Defensive exercises validate CSRF/Origin, exact CORS allowlists, mass-assignment allowlists, record ownership, parameterized SQL search, safe comment display, fixture-only file access, allowlisted SSRF fixture handling, signed JWT verification, business rules, concurrent single-claim semantics, and report persistence.
- The SSRF exercise does not make any network connection; it returns one local fixture for an exact pre-approved URL and rejects all other destinations.
- No lab scans or contacts public hosts or other users' devices.

### Updated curriculum score — 75/100 (provisional pending the new CI run)

| Criterion | Score | Rationale |
|---|---:|---|
| Factual accuracy | 22/25 | Corrected executable Python examples and cross-distribution Linux commands; new server handlers and lab behavior have unit/integration coverage. Independent expert review of every lesson paragraph remains outstanding. |
| Learning progression | 13/15 | CSS fills the former web-styling gap; 9 checkpoints provide review points. Course depth and difficulty are still uneven. |
| Depth and coverage | 12/20 | 104 source lessons across the 8 structured courses and 4 Python parts; broad foundations but many lessons remain introductions, not advanced tracks. |
| Practical work | 12/15 | 255 task prompts, code samples in all 104 source lessons, three-language Docker runner, and 12 real local API/SQLite defensive labs. Learner tasks are still self-attested, not uploaded and graded. |
| Assessment quality | 9/15 | 194 quiz questions, 27 scenario questions, balanced answer positions, and per-question feedback. No full project rubric, adaptive assessment, or substantial auto-graded task suite yet. |
| Field readiness | 7/10 | Local service, real container execution, and defensive API handlers improve hands-on practice. This is not a public bug-bounty target or professional multi-tenant lab; separate-device testing remains necessary. |
| **Total** | **75/100** | **+14 points versus the previous 61/100 review.** |

### Measured content inventory

- 132 generated learning steps.
- 194 quiz questions: 160 source-lesson questions, 27 checkpoint questions, and 7 questions in short units/readiness gates.
- 104 source lessons: 9 JavaScript, 8 HTML, 9 Bash, 10 C, 10 Linux, 12 application-security, 10 security-tools, 8 CSS, and 28 Python.
- 255 task prompts (about 2.45 per source lesson).
- 104/104 source lessons include a code or command sample.
- 12 local defensive API labs.

### Remaining limitations and verification

- The Docker integration job must pass before claiming verified real execution across the three languages.
- The runner requires a local Docker engine and a separate running companion process; the Windows/Android UI does not automatically start it.
- Android uses a computer-hosted service over a trusted local network; HTTP cleartext restrictions can vary by device build, and no physical Android device has been tested here.
- Docker is not a hardened public multi-tenant boundary. Do not expose the service to the public Internet.
- Task checkboxes remain self-attested. No learner source submission is compiled and graded as part of each curriculum task.
- The labs are defensive implementations over synthetic records, not intentionally vulnerable public-facing applications. Their scope is intentionally local and defensive.
