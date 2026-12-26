# NyxLearn — Baseline Quality Review

## Scope inspected

Reviewed the uploaded project archive and the separate `NyxLearn.html` file. The standalone HTML matched the generated `web/index.html` byte-for-byte before these changes. The archive contains the source template, eight course source files, a Python build script, a generated web app, a minimal Supabase schema, Electron/Capacitor configuration, and one GitHub Actions workflow.

## Baseline inventory

- 115 generated learning steps across 11 tracks.
- 159 quiz questions.
- 12 browser-only lab simulators.
- 8 authored course source files.

## Changes in this PR

- Reworked the build script into testable functions with source validation and clearer errors.
- Added automated tests for content counts, IDs, quiz-answer bounds, lab references, and output reproducibility.
- Added Node-based browser-script smoke tests for loading, HTML escaping, lab simulations, completion state, and Supabase sync request behavior.
- Fixed the all-steps-completed state so the learner sees a completion screen rather than being stranded on the last step.
- Improved keyboard focus visibility and minimum control height.
- Made Supabase upsert conflict handling explicit (`on_conflict=user_id`), validated the URL/auth response, surfaced provider errors, cleared the password field, and stopped persisting the email address.
- Added project setup, privacy, and release limitations to the README.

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

## Local verification results

- Python suite: 9 tests passed.
- Node suite: 8 tests passed.
- `main.js` syntax check: passed.
- Python source compilation: passed.
- Live Windows and Android builds and a live Supabase test have not been performed in this environment.
- CI installs npm dependencies with `npm install` because no package lock is committed.
