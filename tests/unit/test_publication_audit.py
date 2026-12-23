"""Synthetic inputs only. Git fixtures live in isolated temporary directories."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zlib

from tools.validation import publication_audit as audit


# Test-only identity. No address is obtained from the user or Git.
MOCK_ADDRESS = b"999999999+synthetic-fixture" + b"@users.noreply.github.com"
MOCK_ID = b"Mohammad Reza Rashidi <" + MOCK_ADDRESS + b">"
MOCK_PIN = hashlib.sha256(MOCK_ID).hexdigest()


def synthetic_commit(identity=MOCK_ID, message=b"fixture\n", tree=b"0"*40):
    who = identity + b" 1000000000 +0000\n"
    return b"tree " + tree + b"\nauthor " + who + b"committer " + who + b"\n" + message


class PublicationPolicy(unittest.TestCase):
    def test_denied_before_any_read(self):
        names = [
            "photo.JpG", "child.HEIC", "record.WaV", "demo.MP4", "set.CSV",
            "x.safetensors", "checkpoint.PT", "copy.TAR.GZ", "file.7z",
            "src/babycare/core/secret.py", ".env", "id_ed25519", "auth.json",
            "src/babycare/core/audio.MP3.py", "sample.ipynb", "unknown", "bad\nname",
            "../README.md", "/README.md", "docs/private/sample.md", ".git/config",
            "runtime/reports/simulation.html", "configs/local/machine.json",
            "registry/models/mock.json", "REGISTRY/models/other.json",
        ]
        with patch.object(audit, "work_bytes") as disk, patch.object(audit, "object_bytes") as blob:
            for name in names:
                with self.subTest(name=name):
                    self.assertTrue(audit.inspect_file(name))
                    self.assertTrue(audit.inspect_file(name, oid="dummy"))
            for mode in ("120000", "160000", "conflict"):
                self.assertTrue(audit.inspect_file("README.md", mode, "dummy"))
            disk.assert_not_called()
            blob.assert_not_called()

    def test_source_controls(self):
        for name in ("src/babycare/core/config.py", "research/datasets/manifest.py",
                     "tests/unit/test_publication_audit.py", "docs/decisions/0002-example.md",
                     "src/babycare/dashboard/index.html", "schemas/audio_v1.json"):
            self.assertIsNone(audit.path_issue(name))
        self.assertFalse(audit.content_issues("README.md", "شبیه‌سازی node-a".encode()))
        self.assertFalse(audit.inspect_file("tools/validation/publication_audit.py"))
        self.assertFalse(audit.inspect_file("tests/unit/test_publication_audit.py"))

    def test_content(self):
        for expected, snippet in [
            ("credential", "api_" + "key = 'DEMO'"),
            ("credential", "pass" + 'word": "DEMO"'),
            ("credential", "Bearer" + " EXAMPLE"),
            ("credential", "-----" + "BEGIN PRIVATE KEY-----"),
            ("personal-path", "/" + "home/example/research"),
            ("personal-path", "C:" + chr(92) + r"Users\example\repo"),
            ("personal-path", "%2F" + "Users%2Fexample"),
            ("personal-path", r"\u002f" + "home" + r"\u002fexample"),
            ("email", "example" + "@example.invalid"),
            ("embedded-media", "data" + ":audio/wav;base64,DEMO"),
            ("embedded-media", "data" + ":image/png;base64,DEMO"),
            ("embedded-media", "<" + "video src='demo'>"),
            ("embedded-media", "A"*300),
            ("embedded-media", ("Q"*64 + "\n")*5),
            ("lfs-pointer", "version " + "https://git-lfs.github.com/spec/v1\n"),
            ("dataset-or-weights", json.dumps(dict(annotations=[dict(id=0)]))),
            ("dataset-or-weights", json.dumps(dict(state_dict={}))),
        ]:
            with self.subTest(expected=expected):
                self.assertIn(expected, audit.content_issues("README.md", snippet.encode()))

    def test_encoded_json_and_lfs(self):
        for key in ("accessToken", "private_key", "refresh_token"):
            data = json.dumps({key: "synthetic-only"}).encode()
            self.assertIn("credential", audit.content_issues("configs/simulation.json", data))
        pointer = "version " + "https%3A%2F%2Fgit-lfs.github.com/spec/v1"
        self.assertIn("lfs-pointer", audit.content_issues("README.md", pointer.encode()))

    def test_synthetic_device_aliases(self):
        for key, node in (("left", "node-a"), ("right", "node-b"), ("child", "node-b")):
            path = f"registry/models/mock-{key}.json"
            manifest = dict(is_mock=True, training_run="synthetic-"+key, source_node=node)
            raw = json.dumps(manifest).encode()
            self.assertEqual(json.loads(raw)["training_run"], "synthetic-"+key)
            self.assertFalse(audit.content_issues(path, raw))
            self.assertEqual(audit.path_issue(path), "research-registry")
            for bad in ("personal-host", None, "node-c", "NODE-A"):
                manifest["source_node"] = bad
                self.assertIn("device-identity", audit.content_issues(path, json.dumps(manifest).encode()))

    def test_renamed_research_records(self):
        for sample in ("BC-" + "V2-B99", "historical_" + "hbb_map50",
                       json.dumps(dict(training_run="20000101_000000"))):
            self.assertIn("research-record", audit.content_issues("README.md", sample.encode()))

    def test_device_aliases(self):
        # File-backed synthetic records retain the alias and run pairing checks.
        expected = {"left": ("sample-one", "node-a"), "right": ("sample-two", "node-b"),
                    "child": ("sample-three", "node-b")}
        with tempfile.TemporaryDirectory(dir="runtime/cache") as folder:
            root = Path(folder).resolve()
            records = root/"registry/models"
            records.mkdir(parents=True)
            for name, run, alias in (("left", "sample-one", "node-a"), ("right", "sample-two", "node-b"),
                                     ("child", "sample-three", "node-b")):
                (records/(name+".json")).write_text(json.dumps(
                    dict(is_mock=True, training_run=run, source_node=alias)))
            with patch.object(audit, "ROOT", root):
                for name, pair in expected.items():
                    path = f"registry/models/{name}.json"
                    manifest = json.loads(audit.work_bytes(path))
                    self.assertEqual((manifest["training_run"], manifest["source_node"]), pair)
                    manifest["source_node"] = "personal-host"
                    self.assertIn("device-identity", audit.content_issues(path, json.dumps(manifest).encode()))

    def test_binary_and_size(self):
        for data in (b"\x00", b"\xff", b"\x07", b"X"*(audit.LIMIT+1)):
            self.assertTrue(audit.content_issues("README.md", data))
        self.assertTrue(audit.content_issues("configs/simulation.json", b"[]"))
        self.assertTrue(audit.content_issues("configs/simulation.json", b"{"))
        with patch.object(audit, "work_bytes", return_value=b"unexpected"):
            self.assertTrue(audit.inspect_file("runtime/cache/.gitkeep"))

    def test_symlink_components(self):
        with patch.object(audit.os, "open", side_effect=[71, OSError()]) as opened, \
                patch.object(audit.os, "close"):
            self.assertTrue(audit.inspect_file("tools/environment/README.md"))
            self.assertTrue(opened.call_args.args[1] & audit.os.O_NOFOLLOW)


class CommitIdentity(unittest.TestCase):
    def test_unset_identity(self):
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", None):
            self.assertIn("commit-identity", audit.commit_issues(synthetic_commit()))

    def test_exact_approval_only(self):
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", MOCK_PIN):
            self.assertFalse(audit.commit_issues(synthetic_commit()))
            for other in (MOCK_ID.replace(b"999", b"888"), MOCK_ID.upper(),
                          MOCK_ID.replace(b"Rashidi", b"Other"),
                          MOCK_ID.replace(b".com>", b".com.invalid>"),
                          MOCK_ID.replace(MOCK_ADDRESS, b"person" + b"@example.invalid")):
                for field in (b"author ", b"committer "):
                    raw = synthetic_commit().replace(field + MOCK_ID, field + other)
                    self.assertIn("commit-identity", audit.commit_issues(raw))

    def test_pin_cannot_approve_personal_domain_or_different_name(self):
        for identity in (MOCK_ID.replace(MOCK_ADDRESS, b"person" + b"@example.invalid"),
                         MOCK_ID.replace(b"Rashidi", b"Other"), MOCK_ID.replace(MOCK_ADDRESS, b"")):
            with patch.object(audit, "APPROVED_IDENTITY_SHA256", hashlib.sha256(identity).hexdigest()):
                self.assertIn("commit-identity", audit.commit_issues(synthetic_commit(identity)))

    def test_required_headers(self):
        tree, author, committer, blank, message = synthetic_commit().split(b"\n", 4)
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", MOCK_PIN):
            for fields in ((author,), (committer,), (committer, author), (author, author, committer),
                           (author, committer, committer), (b"extra " + MOCK_ID, author, committer),
                           (author + b" extra", committer), (author, committer + b"\r")):
                self.assertTrue(audit.commit_issues(b"\n".join((tree, *fields, blank, message))))
            self.assertTrue(audit.commit_issues(synthetic_commit().replace(b"\n\n", b"\n")))

    def test_no_exception_in_body_source_or_tag(self):
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", MOCK_PIN):
            for body in (MOCK_ADDRESS, b"author " + MOCK_ID, b"user" + b"@example.invalid",
                         MOCK_ADDRESS.replace(b"@", b"%40")):
                self.assertIn("email", audit.commit_issues(synthetic_commit(message=body)))
                self.assertIn("email", audit.content_issues("README.md", body))
                self.assertIn("email", audit.content_issues("src/babycare/cli.py", body))
                self.assertIn("email", audit.content_issues("", b"tagger " + body))
            self.assertIn("credential", audit.commit_issues(synthetic_commit(message=b"secret" + b"=DEMO")))


class SnapshotAudit(unittest.TestCase):
    """Model different index, working and historical bytes without a scratch repo."""
    def run_scan(self, *, index=b"ok", past=b"ok", current=b"ok", meta=None,
                 shallow=False, extra=(), untracked=b""):
        if meta is None:
            meta = synthetic_commit()

        def fake_git(*args):
            if args[0] == "rev-parse":
                if args[1] == "--git-path":
                    return b".git/refs\n"
                return str(audit.ROOT).encode() if args[1] == "--show-toplevel" else (
                    b"true" if shallow else b"false")
            if args[0] == "diff":
                return b"README.md\0"
            if args[0] == "ls-files":
                return b"100644 staged 0\tREADME.md\0" if "--stage" in args else untracked
            if args[0] == "for-each-ref":
                return b"oldcommit refs/heads/main\n"
            if args[0] == "symbolic-ref":
                return b"refs/heads/main\n"
            if args[0] == "rev-list":
                self.assertIn("--all", args)
                return b"oldcommit\n"
            if args[0] == "ls-tree":
                return b"100644 blob prior\tREADME.md\0"
            if args[0] == "cat-file":
                if args[1] == "-t":
                    return b"commit\n"
                raw = {"prior": past, "staged": index, "oldcommit": meta}[args[-1]]
                return str(len(raw)).encode() if args[1] == "-s" else raw
            self.fail("unexpected Git operation")

        out = io.StringIO()
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", MOCK_PIN), \
                patch.object(audit, "git", side_effect=fake_git), \
                patch.object(audit, "verify_loose_refs"), \
                patch.object(audit, "work_bytes", return_value=current), redirect_stdout(out):
            code = audit.main(extra)
        return code, out.getvalue()

    def test_clean_and_incomplete(self):
        self.assertEqual(self.run_scan()[0], 0)
        self.assertEqual(self.run_scan(shallow=True)[0], 2)

    def test_independent_snapshots_and_redaction(self):
        for source, scope in (("index", "staged"), ("past", "history"),
                              ("current", "tracked"), ("meta", "metadata")):
            code, output = self.run_scan(**{source: b"secret" + b"=SYNTHETIC_VALUE"})
            self.assertEqual(code, 1)
            self.assertIn("BLOCK "+scope, output)
            self.assertNotIn("SYNTHETIC_VALUE", output)

    def test_untracked(self):
        code, output = self.run_scan(untracked=b"unreviewed.PTH\0")
        self.assertEqual(code, 1)
        self.assertIn("BLOCK untracked", output)
        self.assertNotIn("unreviewed", output)

    def test_explicit_ignored_candidate(self):
        code, output = self.run_scan(extra=["hidden-user.MP4"])
        self.assertEqual(code, 1)
        self.assertIn("BLOCK candidate", output)
        self.assertNotIn("hidden-user", output)


class GitHistory(unittest.TestCase):
    """Run real read-only Git commands on synthetic loose objects, without an index."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=audit.ROOT / "runtime")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.gitdir = self.root / ".git"
        (self.gitdir / "objects").mkdir(parents=True)
        (self.gitdir / "refs/heads").mkdir(parents=True)
        self.head = self.gitdir / "HEAD"
        self.head.write_bytes(b"ref: refs/heads/main\n")

    def scan(self, expected):
        out = io.StringIO()
        with patch.object(audit, "ROOT", self.root), redirect_stdout(out):
            code = audit.main()
        self.assertEqual(code, expected, out.getvalue())
        return out.getvalue()

    def loose(self, kind, body):
        data = kind + b" " + str(len(body)).encode() + b"\0" + body
        oid = hashlib.sha1(data, usedforsecurity=False).hexdigest()
        path = self.gitdir / "objects" / oid[:2] / oid[2:]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(zlib.compress(data))
        return oid.encode()

    def snapshot(self, parent=b""):
        blob = self.loose(b"blob", b"synthetic")
        tree = self.loose(b"tree", b"100644 denied.PTH\0" + bytes.fromhex(blob.decode()))
        identity = b" Fixture <synthetic> 1000000000 +0000\n"
        return self.loose(b"commit", b"tree " + tree + b"\n" + parent +
                          b"author" + identity + b"committer" + identity + b"\nfixture\n")

    def test_empty(self):
        self.assertIn("history=0 metadata=0", self.scan(0))

    def test_commit_identity_history_only(self):
        tree = self.loose(b"tree", b"")
        self.head.write_bytes(self.loose(b"commit", synthetic_commit(tree=tree)) + b"\n")
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", None):
            self.assertIn("BLOCK metadata", self.scan(1))
        with patch.object(audit, "APPROVED_IDENTITY_SHA256", MOCK_PIN):
            self.assertIn("metadata=1", self.scan(0))
            body = synthetic_commit(tree=tree, message=MOCK_ADDRESS)
            self.head.write_bytes(self.loose(b"commit", body) + b"\n")
            output = self.scan(1)
            self.assertIn("BLOCK metadata", output)
            self.assertNotIn(MOCK_ADDRESS.decode(), output)

    def test_unborn_safe(self):
        (self.root / "README.md").write_bytes(b"synthetic")
        self.assertIn("untracked=1", self.scan(0))

    def test_unborn_prohibited(self):
        (self.root / "denied.PTH").touch()
        output = self.scan(1)
        self.assertIn("BLOCK untracked", output)
        self.assertNotIn("denied", output)

    def test_unborn_other_ref(self):
        (self.gitdir / "refs/heads/other").write_bytes(self.snapshot() + b"\n")
        self.assertIn("BLOCK history", self.scan(1))

    def test_detached_only(self):
        self.head.write_bytes(self.snapshot() + b"\n")
        self.assertIn("BLOCK history", self.scan(1))

    def test_missing_detached_object(self):
        self.head.write_bytes(b"1" * 40 + b"\n")
        self.scan(2)

    def test_missing_parent(self):
        tip = self.snapshot(b"parent " + b"1" * 40 + b"\n")
        (self.gitdir / "refs/heads/main").write_bytes(tip + b"\n")
        self.scan(2)

    def test_malformed_current_branch(self):
        (self.gitdir / "refs/heads/main").write_bytes(b"broken\n")
        self.scan(2)

    def test_broken_other_ref(self):
        (self.gitdir / "refs/heads/other").write_bytes(b"broken\n")
        self.scan(2)

    def test_dangling_symbolic_chain(self):
        (self.gitdir / "refs/heads/main").write_bytes(b"ref: refs/heads/missing\n")
        self.scan(2)

    def test_dangling_other_ref(self):
        (self.gitdir / "refs/heads/other").write_bytes(b"ref: refs/heads/missing\n")
        self.scan(2)

    def test_inaccessible_refs(self):
        with patch.object(audit.os, "scandir", side_effect=PermissionError):
            self.scan(2)

    def test_packed_other_ref(self):
        (self.gitdir / "packed-refs").write_bytes(self.snapshot() + b" refs/heads/other\n")
        self.assertIn("BLOCK history", self.scan(1))

    def test_missing_current_object(self):
        (self.gitdir / "refs/heads/main").write_bytes(b"1" * 40 + b"\n")
        self.scan(2)

    def test_corrupt_packed_refs(self):
        (self.gitdir / "packed-refs").write_bytes(b"broken\n")
        self.scan(2)
