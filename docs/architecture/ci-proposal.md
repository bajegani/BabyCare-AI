# Proposed GitHub Actions workflow · inert draft

The source file policy permits reviewed architecture Markdown. This fenced JSON
is a YAML-compatible draft for a future sanitized checkout. It cannot register
an Actions workflow. The proposed destination after separate approval is
`.github/workflows/ci.yml`. Both action references deliberately lack executable
versions. Verify upstream provenance and pin reviewed immutable commits before
activation. No external lookup or hosted run was authorized.

```json
{
  "name": "Simulation validation",
  "on": {"push": {}, "pull_request": {}, "workflow_dispatch": {}},
  "permissions": {"contents": "read"},
  "jobs": {
    "quick": {
      "runs-on": "ubuntu-24.04",
      "timeout-minutes": 5,
      "steps": [
        {"uses": "actions/checkout@REVIEW_REQUIRED", "with": {"persist-credentials": false, "fetch-depth": 0}},
        {"uses": "actions/setup-python@REVIEW_REQUIRED", "with": {"python-version": "3.12"}},
        {"run": "python3 -IBS tools/validation/quality_gate.py quick"}
      ]
    },
    "full": {
      "needs": "quick",
      "runs-on": "ubuntu-24.04",
      "timeout-minutes": 10,
      "steps": [
        {"uses": "actions/checkout@REVIEW_REQUIRED", "with": {"persist-credentials": false, "fetch-depth": 0}},
        {"uses": "actions/setup-python@REVIEW_REQUIRED", "with": {"python-version": "3.12"}},
        {"run": "python3 -IBS tools/validation/quality_gate.py full"}
      ]
    }
  }
}
```

The jobs use hosted Linux, an unprivileged pull request event and no project
secrets, custom credentials, caches, uploaded artifacts, deployment or release
steps. Retain zero artifacts. Only sanitized gate console totals should appear
in ordinary job output. Review fork settings and runner access separately.
A nonzero exit fails the job, including publication findings. Full fetch is
needed for reachable history. Confirm checkout history completeness locally
on that runner. Full includes independent scientific verification and audit.
Endurance remains local.

Before adoption, verify immutable action revisions and runner tools, check the identity and workflow path policy, and review the threat model for untrusted code. Validate candidate-specific synthetic fixtures and the approved test inventory. The [local gate](automation.md) checks the structure of this draft. GitHub syntax acceptance and hosted execution are NOT VERIFIED.

Before activation, test in a disposable runner without privileged caches or persistent storage. Do not use a privileged pull request event. Require protected review of the workflow, scanner, gate and test pins. Treat incoming code and its console output as untrusted. Confirm Node availability, restricted access to logs and least retention supported by the host. Require an independent trusted review of the proposed tree before any distribution. The in-tree scanner alone cannot police changes to itself. Do not publish wheels or benchmark outputs from these jobs.
