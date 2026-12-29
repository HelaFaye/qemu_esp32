# AGENTS.md

These shared rules apply throughout this repository. More-specific nested AGENTS.md files add or specialize rules for their subtree. Follow the repository's CONTRIBUTING, security, build, and test documentation too.

## 1. Understand the actual repository state
- Read this file, README, relevant architecture/design docs, contribution/build/test instructions, and the source involved. Trace call paths, data flow, ownership, and external contracts before editing.
- Inspect active branch, tracking/upstream refs, recent commits, status, staged/unstaged diffs, untracked/generated files, remotes, and submodules. Do not assume the default branch is active.
- Preserve user/other contributors' work. Never reset, clean, force-checkout, force-push, or overwrite changes for convenience. Fetching is not permission to merge or rebase.
- Verify actual source revisions, dependency pins, target architecture, board/device/game revision, and runtime configuration. Treat old notes, names, summaries, and third-party claims as leads, not proof.

## 2. Make small, evidence-led changes
- Prefer the smallest fix for a demonstrated problem. Follow existing architecture, APIs, naming, formatting, resource, timing, and compatibility constraints; avoid speculative abstractions and unrelated cleanup.
- Do not invent measurements, pinouts, register meanings, protocol behavior, supported versions, or performance results. Label facts, measurements, derived values, estimates, hypotheses, and plans distinctly.
- Before changing APIs, wire/file formats, binary layouts, persistent data, or cross-repository contracts, identify consumers and compatibility/migration consequences.
- Keep one authoritative implementation of each model, codec, or controller. A port to another language or runtime stays under parity tests on shared fixtures, with the tolerance stated.
- Add focused regression coverage for confirmed bugs. Keep unrelated refactors separate.

## 3. Plans, progress, and handoffs
- For substantial work, read the existing plan, progress/status log, decisions, and handoff first. Continue the existing record; do not create competing documents.
- Update plans when scope, priority, dependencies, or sequence change. Update progress as evidence arrives. At the end of each work session/turn that advances the project, update the relevant progress and handoff.
- Record date, changes/rationale, exact files/commits, commands and CI run links, observed results, unresolved questions, and what remains unverified.
- A handoff must work without chat history: branch/ref and commit, worktree caveats, authoritative docs, verified facts, failed/blocked checks, artifacts/logs, risks, and ordered next steps.
- Do not create tracking docs for trivial edits. Keep README, roadmap, issues, plan, progress, and handoff status consistent.

## 4. Verify the actual target
- Identify target architecture, OS, toolchain, SDK/framework, board/device revision, runtime, and configuration. Run narrow tests first, then broader affected build/integration checks.
- Inspect output and exit status. Run applicable format, lint, static analysis, sanitizer, unit/integration, packaging, generated-file, and diff/whitespace checks.
- Use the most accurate emulator for the actual target/peripherals; prioritize fidelity over raw speed, then optimize runtime. Prefer running the real target firmware/software image over host-only approximations when supported.
- For ESP32 firmware, use qemu_esp32 for ESP32-S3/C5 checks when its SoC/board/peripheral models cover the path. Preserve chip differences; one variant's model does not prove another.
- For GBA behavior, use mGBA or another validated GBA emulator. For other non-x86 targets, select an emulator that models that actual architecture/peripherals.
- A host build, x86 CI, mock, simulator, emulator, static analysis, or ERC/DRC pass proves only what that method covers. Use physical hardware for electrical, analog, RF, thermal, acoustic, mechanical, sensor, or timing claims not faithfully modeled.
- Report exactly what passed, failed, was skipped, and remains unverified. Compilation alone does not prove runtime, compatibility, safety, or performance.

## 5. Integrate CI into existing workflows
- Before adding a workflow, inspect .github/workflows, triggers, jobs, matrices, permissions, and reusable workflows.
- When an existing workflow has the right trigger and purpose, add the check as a step, job, matrix entry, or reusable-workflow call. Do not duplicate triggers or repeat setup/build/test work in a separate workflow.
- Add a separate workflow only for a genuinely distinct trigger, permission boundary, schedule, runtime/isolation need, or lifecycle that materially benefits from separation; document why.
- Add deterministic regression tests and CI for reproducible defects. Use fixtures/mocks for external services/hardware; routine CI must not depend on live endpoints or destructive device operations.
- CI gates must not depend on wall-clock timing, host load, or unseeded randomness. Use fixed seeds, recorded fixtures, and stated numerical tolerances; report timing and performance measurements without gating on them.
- For non-x86 targets, use an appropriate emulator, cross-toolchain, container, or correctly configured self-hosted runner. Keep hardware and long performance runs separate from fast regression gates.
- Verify the workflow on the actual PR/branch head and inspect logs/artifacts. A workflow file or queued job is not a passing test.

## 6. Review upstream and dependencies regularly
Applies to forks and to copied/vendored code, submodules, patches, generated code, and material dependencies.
- At least monthly while an integration is active, and before releases/major integration work, check authoritative upstream commits, supported branches, tags/releases, changelogs, compatibility notes, security advisories, and fixes for known local issues.
- When touching an upstream-derived component, check again; compare the exact local pin/vendor/submodule revision with the relevant upstream revision. Verify the real source repository and fork parent.
- Record date, upstream repository and exact refs/versions inspected, relevant changes, and whether adopted/deferred/rejected with reason. Use existing dependency/plan/progress/handoff docs; add a tracker only when useful.
- Do not blindly merge or update to latest. Preserve local adaptations and patch provenance; review diffs and API/ABI changes; adopt focused, reversible updates. Explain intentional pins and unvalidated newer versions.
- After updates, run relevant upstream tests and this repository's integration/regression checks. Recheck licensing, attribution, and security.
- Contribute generally useful fixes to the owning upstream project when appropriate. Record issues/PRs/commits and local backports; avoid unexplained private divergence.

## 7. Provenance, safety, terminal and Git discipline
- Retain provenance for technical claims: source/path/commit, datasheet revision/page, firmware/model hash, tool version, setup, reproducible command, units, and uncertainty.
- Separate raw observations from interpretation. Preserve negative results and contradictions; resolve or label them unresolved.
- Treat raw captures, measurements, and source files as immutable once recorded. Derive results into separate files with a reproducible script, recording input hashes, tool versions, and conditions; never edit a raw file to change an analysis.
- Do not commit credentials, private keys, proprietary firmware/BIOS, copyrighted ROMs/assets, private device data, or excluded generated files. Prefer synthetic fixtures and documented local inputs.
- A public download link is not a licence. Check redistribution terms before committing third-party CAD, datasheets, datasets, or media; otherwise record the source URL and hash and keep the file local. Do not commit audio/video recordings, specimen photographs, or serial numbers unless their owner has cleared them.
- Default physical/destructive operations to read-only/simulation. Require explicit authorization for flashing, writes, calibration, high-current or irreversible actions; record target, operation, safe state, and recovery path.
- Prefer short sequential terminal commands with visible output. Avoid opaque multi-step shell chains; do not use `set -e`, `exec`, or `exit` to conceal/bundle failures. Verify command paths, capitalization, options, branch names, and tool versions. Never force-push shared history.
- Review the final diff, status, generated files, and test results before reporting.

## 8. Keep AGENTS.md current as the project evolves
- Treat this file as a living set of operational instructions, not a one-time policy snapshot. When work reveals a durable project-specific rule, corrected path or command, new build/test entry point, changed dependency/upstream relationship, emulator limitation, hardware constraint, recurring failure, security boundary, or useful workflow preference, assess whether AGENTS.md should be updated.
- Update the narrowest applicable AGENTS.md in the same workstream/session once the change is verified. Put subtree-specific rules in the relevant nested file; put repository-wide rules at the root. Do not duplicate a rule across files when inheritance already covers it.
- Keep branch focus, scope, and status in that branch's plan, progress, or handoff documents. A branch may append a short branch-focus section after the project-specific rules, but must not carry a modified copy of the shared sections; change shared sections on the default branch first.
- Keep instructions evidence-based and actionable. Prefer a concise rule and a pointer to the authoritative design/procedure document over copying large explanations or volatile status into AGENTS.md.
- Remove or revise obsolete, contradicted, overly broad, or disproven instructions when new evidence supersedes them. Check the rest of the file and relevant nested guidance for conflicts before editing.
- Do not add one-off task notes, guesses, personal commentary, or temporary debugging steps. Record transient findings in progress/handoff docs instead.
- Verify referenced files, commands, workflow names, branch names, and dependency versions against the current tree before recording them. At the end of substantial work, include any AGENTS.md maintenance in the diff review and handoff/progress note.

## Project-specific rules

This is a QEMU fork adding ESP32-family SoCs, peripheral models, board wiring, radio models, and real-firmware integration tests. Emulator correctness is the product's central deliverable.

- Read `docs/plan.md`, `docs/testing.md`, board docs, patch series, and the upstream QEMU/Espressif QEMU lineage before changing a model. Identify the exact SoC, register block, reset state, interrupt path, timing, and driver behavior involved.
- Every device-model change should have qtests that exercise registers, side effects, pins/buses, interrupts, error cases, timing, and reset. Keep tests adjacent to the patched QEMU device implementation.
- Prefer unmodified firmware built from its real project and pinned commit as an integration test. Keep firmware build provenance and board configuration in `firmware/`; verify console output, screens, bus transactions, and radio behavior rather than merely process exit.
- Do not pass a test by weakening or bypassing the guest's real checks. Model the hardware behavior the driver expects; add negative/fault-injection cases where appropriate.
- Use sanitizers for model code that parses guest/network input. Run qtests and Python test suites after changes, then affected real-firmware CI checks. Keep CI jobs bounded and deterministic and archive traces/logs for failures.
- Treat ESP32-S3 and ESP32-C5 firmware testing as a first-class use case. Preserve SoC-specific differences; never assume a peripheral/register map is shared across variants without datasheet/IDF evidence.
- Backport upstream QEMU and Espressif fixes when relevant, and send model fixes upstream where maintainable. Keep local-only models/patches clearly identified and rebases reviewable.

## Upstream/dependency scope
Verified GitHub fork metadata: parent repository is `Ebiroll/qemu_esp32`.

Track upstream QEMU and Espressif QEMU/ESP32 model sources independently, alongside ESP-IDF driver expectations and chip technical reference manuals. Model updates require device tests and real-firmware integration.


## Cross-project ESP32-S3 GPIO and I2SPI model validation

This repository carries cross-project ESP32-S3 model/firmware validation, including a standalone GPIO-validation target and I2SPI/fan-hub support patches. Keep reusable silicon models separate from board-specific firmware fixtures.

- Read `docs/plan.md`, `docs/progress.md`, `docs/testing.md`, firmware target READMEs, and `patches/espressif-qemu/README.md` before changing model or workflow behavior.
- Keep the exact Espressif QEMU base revision and ordered patch series pinned. A patch-application failure means no build or qtests ran; never report the later gates as passed.
- Validate every numbered patch against the cumulative source produced by all preceding patches, not only the upstream base or a remembered pre-patch file. Use stable source context rather than relying on absolute hunk line numbers; validate hunk counts structurally, then require the actual `git am`/build/qtest workflow. If a patch fails to apply, state that compilation and qtests did not run.
- When a patch repeatedly fails despite visually matching `nl -ba` output, add `sed -n l` and `git apply --reject` diagnostics to the ordered patch runner. Treat the reject files as the source of truth; do not infer successful application from host-tool/Python tests or valid hunk counts.
- GPIO model changes must cover GPIO matrix and IO_MUX routing, input/output enables, pulls, edge/level interrupts, reset, and external-drive behavior. Board validation firmware must print its selected pin map and distinguish firmware GPIO numbers from analyzer channels.
- Keep SoC silicon behavior separate from board-level HW-747 wiring assumptions. QEMU pin routing cannot prove continuity, pad loading, logic voltage, USB recovery, or physical signal integrity.
- I2SPI selector models must preserve the one-hot armed-target invariant and v3 wire contract. Fan-hub READY/status extensions must remain separate from sensor-power semantics and must not alter existing SlimeVR node behavior.
- Capture waveforms (the GPIO logic analyzer, `firmware/gpio-validate/capture.py`) with `-icount shift=N,sleep=off`: with `sleep=on`, idle virtual time follows the host clock and model edges come late and bunched. Edges then land on a 2^N ns grid (docs/plan.md, section 4).
- A firmware's emulator build that runs NimBLE over `CONFIG_BT_NIMBLE_TRANSPORT_UART` must link `bluetooth/nimble_hci_uart_lock` and pass its `check.py`: ESP-IDF's UART HCI transport holds one outbound packet and aborts at `hci_uart.c:208` when ACL data and an HCI command are sent from different tasks (`bluetooth/nimble_hci_uart_lock/README.md`).
- Under `-icount` the vCPU runs while the main loop handles chardev input, so virtual time moves during a device's command handling and a due timer can still be pending at the next command. Time related events from one clock reading, and make a model's state at the next external event correct whether or not a pending timer has run (patch 0053, docs/progress.md 2026-12-28).
- Use qtests for isolated register/state/interrupt transitions and real firmware for integration. Do not use a firmware boot as evidence for an unexercised peripheral or a missing signal route.
- Extend existing QEMU/device and firmware workflows; keep physical characterization firmware builds distinct from actual hardware capture claims.
