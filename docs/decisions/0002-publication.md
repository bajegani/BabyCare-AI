# Decision 0002 · Local publication gate

The owner prohibits uploading private assets even to a private repository. The audit runs locally with Python 3.11+ and the installed Git CLI. It has no upload, repair, staging or history editing mode. No hook or CI job is installed.

## Identity and provenance

Use only node-a and node-b for synthetic host aliases. Preserve original run identifiers, times, parent relationships, measurements and verification status locally. Keep device mappings, research records, original reports and session evidence out of all hosted repositories.

## Reading the result

- **tracked** checks files on disk at indexed paths. **untracked** checks other Git-visible files. Pass other proposed files as explicit checkout-relative arguments, including any ignored artifacts considered for publication. The command always runs all checks. Supply individual files, not folders.
- **index** checks every indexed blob independently of disk. **staged** is the subset added or changed against HEAD. A clean staging area can still contain the original indexed versions of edited files. A missing tracked file blocks the audit until reviewed.
- **history** inspects each distinct path, mode and blob combination across HEAD and all local refs. **metadata** checks commit and annotated tag contents, including email addresses. Findings include one containing object ID. A shallow or incomplete checkout cannot pass. Unreachable objects, remote-only history and ignored local storage are outside the default scan.
- Results show categories and known public filenames. Other names use the first 12 hex digits of SHA-256 over the checkout-relative filename bytes. Match these locally. Never paste raw matches or credentials into reports.

## Unborn branches (C1-C-Fix01)

Before the first commit, HEAD names a local branch that has no ref yet. Verify
the direct symbolic target, its Git ref syntax and its absence from both the
ref listing and the loose branch path. Only then run `rev-list --all` without
the extra HEAD argument. Existing branches and detached checkouts still use
`rev-list --all HEAD`. A failed traversal is never retried with fewer roots.

The audit expects the Git files ref backend. It checks loose refs against
Git's listing because Git can silently omit a dangling symbolic ref. A Git
diagnostic, inaccessible directory, unresolved ref or concurrent lock can
make inspection incomplete. Retry on a stable checkout after investigation.
Exit 2 blocks incomplete inspection, exit 1 blocks findings and exit 0 still
requires manual review. The same file and privacy checks apply in all cases.

## Boundaries

The checker rejects non-approved paths by name before reading contents. Only reviewed text locations are eligible. It refuses links, non-regular files, nonempty layout markers, files above 1 MiB and unapproved formats. The independent path policy and .gitignore must both be reviewed when adding a new public file type. Keep unknown files excluded.

Text checks use patterns, encoding checks and limited JSON inspection. They can miss disguised content, split strings, new credential formats and identifying information in ordinary prose. A file masquerading as permitted source cannot be classified by name alone. Do not direct the checker at private media or credential stores. It cannot establish consent, ownership, licensing or scientific validity.

## Repository boundaries and rights review · Git-01B1

Dev's original foundation commit contains identity metadata and machine paths in three earlier documents. Editing working files does not change those indexed or committed versions. Public started with a separate Git directory. At Git-01B1 it has an unborn main branch and empty index. No Dev history or local environment inventory was imported. Earlier development milestones describe Dev work and historical research.

At Git-01B1 the owner supplied the intended author credit in the [README](../../README.md). Credit, a successful audit and matching checksums do not establish redistribution rights. Do not rewrite history, change account settings or publish raw evidence.

## Private checkpoint preparation · Git-01B3

The owner declared personal development with AI assistance for R1–R5, as recorded in the README. Git-01B2 found evidence of shared requirements but could not verify independent creation of every line. No independent conclusion about legal title or commercial use follows. Licensing was deferred at that milestone. See the [subsequent software license decision](0016-software-license.md). The intended destination remains private. No upload is authorized.

The owner excluded historical model records (R6). Dev retains its local records and original validation tests. Public omits the registry, generalizes historical references and uses in-memory synthetic fixtures. The gate rejects registry paths before reading files and checks for recognizable record content under other names. The local research checkout is outside the proposed staging list.

### Commit identity

At Git-01B3 there was no approved address. The owner subsequently approved an exact GitHub noreply identity for the first checkpoint. The scanner preserves that digest for both author and committer. An unborn branch can pass a content audit because it has no commit metadata. That result grants no identity approval.

The approved scanner pins the SHA-256 of the UTF-8 bytes of `Name <address>` with one space and no trailing newline. The name must match the project author exactly. Both author and committer must match that same digest and the restricted GitHub noreply format. Approval is case-sensitive. No Git setting, environment variable or command argument can supply it. A digest checks equality only. It cannot prove who made a commit or keep the address private once committed.

Only standard unsigned commit headers with a tree, optional parents, one author and one committer qualify. Missing, duplicate, reordered or extra headers block inspection of that commit as approved. Emails in files, messages and annotated tags remain prohibited, including the approved address. Other privacy checks still apply to the entire object. Recheck the index before committing and all reachable history before any authorized transfer.
