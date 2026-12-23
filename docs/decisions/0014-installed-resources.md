# Decision 0014 · Package data and writable state

The original wheel shipped only the dashboard. Importing the V2 class table failed because the checkout-relative manifest was absent. [Decision 0013](0013-release-candidate.md) describes that earlier release boundary.

Keep the root JSON files as the single source of truth. Map the two resource directories into the babycare package with an explicit setuptools list. Include only the reviewed templates and JSON names as package data. Check every built member against the intended source and metadata. No runtime fetch, alternate class table or working-directory configuration fallback is allowed.

The simulator recognizes the source layout by the src parent and project metadata. Package-local resource directories take precedence. Configuration, event validation and benchmark pinning use the resulting resource root. Output directories are resolved separately for diagnostics, replay and benchmark exports. A trusted working directory owns installed outputs. Linked runtime directories are rejected. This is a local trust assumption, with no protection against a hostile concurrent filesystem writer.

Full includes an isolated layout test built from the declared file mappings. Check real wheels separately using [the installation guide](../architecture/installation.md). Recheck the archive inventory, installed console and module, frozen exports and loopback shutdown on each packaging change. The wheel is a local test product. Keep it outside version control.
