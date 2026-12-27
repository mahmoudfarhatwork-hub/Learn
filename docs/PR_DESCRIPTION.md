# PR: Harden NyxLearn build, progress sync, and CI quality gates

## Summary

This change imports the provided NyxLearn source project into the approved repository and adds a first maintainable development baseline.

## Changes

- Rebuild and validate all source lessons before generating the web application.
- Add automated Python and Node test suites.
- Fix the final-completion screen and improve keyboard focus, input sizing, and landmark labels.
- Improve Supabase progress sync validation, upsert conflict handling, transport security, and credential handling.
- Restrict Supabase progress access to the authenticated row owner and remove delete/anonymous table grants.
- Harden Electron BrowserWindow defaults.
- Add quality, Windows Portable, and Android Debug CI jobs.
- Document development commands, current product boundaries, and outstanding release checks.

## Verification

- Python: 9 passed.
- Node: 8 passed.
- `node --check main.js`: passed.

## Not verified yet

- Windows Portable EXE build and clean-machine launch.
- Android Debug APK build and device/emulator launch.
- Real Supabase account isolation and concurrent-device merge behavior.
- Dependency audit and reproducible install via a committed package lock.

## Safety boundary

All current security labs are browser-only simulations. This PR does not add a real target scanner or execute learner-supplied code.


## Curriculum improvement — phase 1

- Added eight scenario-based track checkpoints and 24 scored questions across Linux, Bash, HTML, JavaScript, Python, C, security tools, and application vulnerabilities.
- Balanced correct-answer positions deterministically by option count to remove the previous first-choice bias.
- Added per-question explanations for correct, incorrect, and unanswered quiz responses.
- Updated regression tests for the 123-step / 183-question inventory and the new assessment/feedback behavior.

The checkpoints remain multiple-choice assessments. They do not execute learner code, and the manual task checkboxes are not independently graded.


## Curriculum improvement — phase 2: CSS

- Added eight structured CSS lessons covering selectors/cascade, box model, display/position, units/variables/typography, Flexbox, Grid, responsive design, and accessibility.
- Added eight code examples, hands-on tasks per lesson, and a three-question CSS scenario checkpoint.
- Target curriculum inventory is now 132 generated steps and 194 questions, with 9 scenario checkpoints and the existing 12 browser-only security simulations unchanged.
- Added tests for CSS lesson ordering, question counts, code/task coverage, and the updated app inventory.

The course examples are instructional snippets, not a live CSS grading engine; learner tasks remain self-attested.


## Curriculum improvement — phase 3: correctness of examples

- Replaced the non-runnable commented HTTP snippet with an executable local HTTP/JSON round trip and timeout cleanup.
- Made the SQLite insertion example idempotent across repeated runs.
- Added an executable optional NumPy/Pandas example and validated numeric/missing data handling.
- Added map coordinate range/dimension validation and tests for edge points and invalid inputs.
- Corrected Linux service/package examples for cross-distribution differences and fixed the Bash loops lesson explanation.
- Added Python regression tests that execute the revised examples.


## Local code runner and server-backed defensive labs

- Added \`runner/server.py\`, a token-protected local HTTP service bound to loopback by default.
- Added Docker-backed Python, JavaScript, and C execution with network disabled, non-root identity, read-only source/root filesystem, dropped capabilities, no-new-privileges, CPU/memory/process/time/input/output limits, and bounded concurrency.
- Replaced 12 browser-side regex lab callbacks with API calls to Python handlers and SQLite over synthetic data.
- Defensive checks cover CSRF/Origin, CORS, mass assignment, record ownership, parameterized SQL, safe text handling, fixture-only file access, SSRF allowlisting without outbound requests, JWT signature validation, business rules, concurrent claims, and report persistence.
- Added unit, HTTP, and opt-in Docker integration tests.
- Added a CI job to build the sandbox image and run real Python/JavaScript/C container tests.

## Updated quality review

The provisional curriculum/platform review is **75/100**, up from 61/100. The detailed rubric, measured inventory, and limitations are in \`docs/quality-review.md\`. This score remains provisional until the new Docker integration CI job completes.
