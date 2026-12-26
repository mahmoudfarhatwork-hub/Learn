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
