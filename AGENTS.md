# Agent Instructions

## Working method
- Read this file, the README, contribution/build instructions, and relevant source before editing. Trace the actual call path and data flow; do not infer behavior from filenames or old notes alone.
- Check the current branch, worktree status, diff, remotes, and submodules before changing anything. Preserve existing user edits and uncommitted work; never reset, clean, force-push, or overwrite it to make a task easier.
- Make small, reviewable changes. Prefer short sequential shell commands whose failures remain visible; do not use `set -e`, `exec`, or `exit` to bundle multi-step work.
- Distinguish implemented behavior from plans, guesses, and unverified device behavior.

## Plans, progress, and handoffs
- For substantial or multi-step work, keep the repository's plan, progress log, and engineering handoff current. Read them before work, update them as decisions or evidence change, and update relevant documents at the end of each work session.
- Record what changed, why, exact verification performed (commands and CI run links when available), results, remaining gaps, and next actionable steps. Do not mark work complete merely because code was written.
- Reuse the existing documentation structure. Create a new plan/progress/handoff document only when the work warrants a durable record; avoid duplicate or stale status documents.

## Verification and claims
- Before claiming success, inspect the diff and run the narrowest relevant tests, then broader build/integration checks affected by the change. Check formatting, generated outputs, and CI results where applicable.
- Add deterministic regression tests for bugs. Prefer fixtures and mocks; do not turn a test into a destructive or live-device operation.
- State exactly what passed, what failed, what was skipped, and what remains unverified. A host test, mock, or emulator result is not proof of physical-device behavior.

## Automation and upstream work
- Put repeatable, deterministic checks in CI when practical, extending existing workflows rather than adding redundant jobs.
- When a change fixes an upstream defect, inspect the current upstream implementation and contribution rules. Keep local changes separable, preserve attribution and license notices, and send a focused upstream fix or backport when useful. Do not blindly merge upstream or overwrite project-specific work.

## Project-specific guidance
This is a QEMU fork adding ESP32-family SoCs, peripheral models, board wiring, radio models, and real-firmware integration tests. Emulator correctness is the product's central deliverable.

- Read `docs/plan.md`, `docs/testing.md`, board docs, patch series, and the upstream QEMU/Espressif QEMU lineage before changing a model. Identify the exact SoC, register block, reset state, interrupt path, timing, and driver behavior involved.
- Every device-model change should have qtests that exercise registers, side effects, pins/buses, interrupts, error cases, timing, and reset. Keep tests adjacent to the patched QEMU device implementation.
- Prefer unmodified firmware built from its real project and pinned commit as an integration test. Keep firmware build provenance and board configuration in `firmware/`; verify console output, screens, bus transactions, and radio behavior rather than merely process exit.
- Do not pass a test by weakening or bypassing the guest's real checks. Model the hardware behavior the driver expects; add negative/fault-injection cases where appropriate.
- Use sanitizers for model code that parses guest/network input. Run qtests and Python test suites after changes, then affected real-firmware CI checks. Keep CI jobs bounded and deterministic and archive traces/logs for failures.
- Treat ESP32-S3 and ESP32-C5 firmware testing as a first-class use case. Preserve SoC-specific differences; never assume a peripheral/register map is shared across variants without datasheet/IDF evidence.
- Backport upstream QEMU and Espressif fixes when relevant, and send model fixes upstream where maintainable. Keep local-only models/patches clearly identified and rebases reviewable.

## Fork maintenance
- This repository is a fork. Check the parent project's current code, release notes, and contribution guidance before changing inherited behavior. Keep local changes distinguishable from upstream changes, preserve notices, and prepare focused upstream contributions for fixes that benefit the parent project.

## Regular upstream review

- This repository contains forked or adapted upstream code. At the start of work that touches inherited code, check the parent project's current development branch, recent commits, tags/releases, changelog, and contribution guidance.
- Review upstream currency at least monthly while the fork is active, and again before releases or major integrations. Record the date and exact upstream ref reviewed, relevant changes, and whether each was adopted, deferred, or rejected with a reason.
- Compare before syncing. Prefer focused backports or cherry-picks; do not blindly merge upstream or discard local adaptations. Verify API/build compatibility and run the affected tests after each adopted change.
- Send generally useful fixes to the owning upstream project when appropriate, preserving licensing and attribution. Link relevant upstream issues, pull requests, and source commits in the handoff.
