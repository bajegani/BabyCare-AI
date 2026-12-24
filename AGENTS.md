# BabyCare-AI working agreement

Treat node-a and node-b as two Linux hosts for one project. Read PLAN.md and the current approval before editing. A roadmap entry does not authorize execution. Stop at each phase boundary for human approval.

## Preserve the research

- Work only in the checkout and phase authorized by the owner. This sanitized tree must run independently of research storage. Keep the historical BabyCare-AI and BabyCare-Remote trees (including SSHFS) read-only. Never sync, clean, rename or patch historical assets.
- Preserve original code, libraries, runs, weights and datasets in place. Review provenance, license and dependencies before authorized reuse. Record the source host, version, parent run, class schema, split and verification status. Use null for unknown measurements. Never select weights by modification time.
- Label evidence Verified, Experimental or Unknown. Distinguish metadata, execution and evaluation. Report historical HBB separately from OBB. Require independent group splits and human-reviewed labels for scientific claims.
- Require explicit approval for private data access, model execution, downloads, training, dependency or environment changes, device tests and inter-host networking. Reuse existing compatible interpreters per worker. Keep the simulation core standard-library only.

## Safety and privacy

- Default to simulation. Require is_mock on every event and label synthetic output visibly. Keep health separate from detections. Reject invalid input and flag stale or missing sources.
- Separate inference, policy and actuation. Speech is informational. No physical backend, firmware imports, ESP32 calls, GPIO, PWM, live capture or audio playback in the MVP. Configuration alone must never enable motion.
- Use deterministic synthetic tests with fixed clocks and seeds. Check malformed events, lost workers and blocked movement. Require zero physical commands.
- Store machine paths and secrets only in ignored configs/local. Write outputs under runtime or an approved research location. Keep private media, real transcripts, credentials and connection details out of logs and Git.

## Permanent publication policy

- [Decision 0017](docs/decisions/0017-gallery.md) permits local preparation of exactly the 16 hash-pinned best.pt gallery files. They require separate explicit Git and distribution approvals. Do not expand the list or substitute other files.
- Except for that exact approved scope, never upload personal or child images, video, private recordings, datasets, trained weights, checkpoints or credentials. This applies to public and private repositories, Git history, LFS, releases, issues, attachments, CI artifacts and evidence packs. Embedding, encoding or archiving does not remove this prohibition.
- Do not open or copy private media or access authentication tokens. Never publish raw sessions, personal paths, local logs or private device identities. Refer to hosts only as node-a and node-b. Keep scientific run IDs, dates and parent relationships intact.
- In addition to the precise exception above, only consider reviewed source, documentation, safe metadata and synthetic generators. Keep the default-deny .gitignore. Never force-add ignored content. Treat symlinks, unknown binary files and unexpected formats as blockers.
- Run `python3 -IBS tools/validation/publication_audit.py` from the checkout before preparing a commit and again on the final index and release candidates. Stop on any finding or incomplete audit. Review historical identity separately with the owner. Never rewrite history or change Git identity without explicit authorization.
- Review every proposed artifact and its provenance manually. A clean scan does not authorize publication. Obtain explicit owner approval for staging, committing, remote creation, pushing, release, visibility changes or any external submission.

## Change review

Keep main testable. Use focused branches when Git work is authorized. Obtain approval before committing, creating remotes or publishing. Update tests, CHANGELOG.md and docs/decisions for relevant changes. Review git status including untracked files and report checks, limitations and pending approvals.

## Source candidate review

Run the [local gates](docs/architecture/automation.md) from a complete checkout. Keep proposed automation inactive. Document per-file origins, AI assistance where known and any adaptations with their revisions and notices. Maintain deterministic scientific definitions and full reporting of abstention. Validate the candidate independently. Require separate approval for every distribution boundary.

Use the [contribution checklist](docs/architecture/contribution.md) and [wheel checks](docs/architecture/installation.md) for packaging revisions. Inspect the distribution separately from source. Keep builds, logs and submission drafts outside the proposed Git inventory.
