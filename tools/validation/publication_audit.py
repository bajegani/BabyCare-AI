"""Read-only publication gate for this checkout. Never print matched data."""
from __future__ import annotations

import hashlib
import html
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
LIMIT = 1024 * 1024
FIXED = {
    ".gitignore", "AGENTS.md", "README.md", "PLAN.md", "CHANGELOG.md", "pyproject.toml",
    "tools/environment/README.md", "third_party/README.md",
    "src/babycare/dashboard/index.html", "configs/classes_v2.json", "configs/simulation.json",
    *(f"schemas/{name}_v1.json" for name in ("event", "audio", "fusion", "pose", "speech", "vision")),
}
SOURCE = re.compile(
    r"(?:(?:src/babycare(?:/\w+)?|tests/\w+|tools/\w+|research/(?:annotation|datasets|evaluation|training))"
    r"/[\w-]+\.py|docs/(?:architecture|decisions|protocols|research)/[\w-]+\.md)", re.ASCII
)
# The allowlist rejects unknown formats too. These suffixes give more specific
# diagnostics, including for double extensions or case variants.
GROUPS = {
    "media": "jpg jpeg jpe jfif png webp svg avif gif bmp tiff tif heic heif raw dng ico "
             "mp4 mov avi mkv webm mpeg mpg 3gp flv wmv m4v wav wave mp3 m4a ogg aac flac opus aiff pcm",
    "dataset": "csv tsv jsonl ndjson parquet arrow xls xlsx sql db sqlite sqlite3 hdf hdf5 mat "
               "npy npz pickle pkl tfrecord records lmdb feather ipynb",
    "weights": "pt pth ckpt onnx keras h5 safetensors pb engine tflite gguf caffemodel weights "
               "bin mlmodel torchscript joblib trt",
    "archive": "zip rar 7z tar tgz gz bz2 xz zst lz4 whl jar deb iso",
    "credential-file": "pem key p12 pfx ppk jks kdbx env netrc npmrc",
}
SENSITIVE = re.compile(
    r"credential|secret|password|passwd|token|api[-_]?key|private[-_]?key|"
    r"(^|/)(?:id_rsa|id_ed25519|auth|\.env|\.aws|\.ssh|\.codex|\.git)(?:[./]|$)"
)


# Only these anonymous, pre-annotated best.pt stills qualify. Keep the
# pins in the scanner itself, independent of gallery presentation data.
GALLERY = {
    "gallery/plate-01.jpg": (713696, "586b0b23254782b3830bbdd1425ba6ed5f9231028a5e1c7c6f96b4c0b4537dcb"),
    "gallery/plate-02.jpg": (729320, "d4090102fa808f7744a257df42383b2e17af874ceafda17c7a36102881520792"),
    "gallery/plate-03.jpg": (595139, "f493dbe23aa891567d3ca37b857300d5114fad1ecc49d32dfb8363ce46b09833"),
    "gallery/plate-04.jpg": (1841414, "611e0d77ed7ea2bdce39491e7e31e371c4d84ab19e22edfa608c33e45f39e02c"),
    "gallery/plate-05.jpg": (1173643, "948dbe31a3f90e1bae04bd1cb26b4c5be7ff2ba8c74ac8fc3297565608080f74"),
    "gallery/plate-06.jpg": (1588307, "aef3cd04bd2937acc419cf4687abfeea4e8a2a3526a28cd9287164c71fafcdcb"),
    "gallery/plate-07.jpg": (1374722, "baae289693e26aef959e19883c7a79fded8fbd117ae6f6a6106987f1264c2b33"),
    "gallery/plate-08.jpg": (1272967, "e66b0f377f190cc9c1fd76462db1544f790805fdd93fcb23b1e79b4558da2ec6"),
    "gallery/plate-09.jpg": (1540585, "3bc7f06edff5aba319d80aceba4f48b3bb9001265249d12e918ec329ca350d28"),
    "gallery/plate-10.jpg": (1309340, "38a6ef91543c46cf845bafc14a12d8b65282482e60c9fd0340bc47438a423058"),
    "gallery/plate-11.jpg": (1227821, "5609cf5682f6740b56d91fd42ee807d12d72c4e060feb1ff9e003114fa16a614"),
    "gallery/plate-12.jpg": (1552471, "dd418c8590da5e05b42243cb1fc22d15b0445a66da77545fc01d5b7ad9628671"),
    "gallery/plate-13.jpg": (1188180, "eb4a8f92592d122fbfb0d0f815fb60fa5f6fa20f9b3eaf699a7293d9882ebc77"),
    "gallery/plate-14.jpg": (972112, "6acb425a4309b7f844121d1e3b4f638a4ca0f9bea56957709e93f2fcb2f91cbe"),
    "gallery/plate-15.jpg": (1317544, "3b6cb590c2816619fa41f3cd86eb861a066f9fbb21916b17dc16f0b0121dd3f8"),
    "gallery/plate-16.jpg": (1451012, "e688923fb83f3e937eadfcd780bda5849bd63caedf6839c29808532559bee94f"),
}


def byte_limit(name):
    return GALLERY[name][0] if name in GALLERY else LIMIT


def gallery_issues(name, raw):
    pin = GALLERY.get(name)
    if not pin or len(raw) != pin[0] or hashlib.sha256(raw).hexdigest() != pin[1]:
        return {"media"}
    # Fixed JFIF header with no thumbnail. Reject comments, additional
    # application segments, multiple scans and appended payloads.
    if not raw.startswith(bytes.fromhex("ffd8ffe000104a46494600010100000100010000")):
        return {"media"}
    offset = 20
    for marker in (0xdb, 0xdb, 0xc0, 0xc4, 0xc4, 0xc4, 0xc4, 0xda):
        if raw[offset:offset+2] != bytes((255, marker)):
            return {"media"}
        length = int.from_bytes(raw[offset+2:offset+4], "big")
        if length < 2 or offset + length + 2 > len(raw):
            return {"media"}
        offset += length + 2
    if not raw.endswith(bytes((255, 217))) or offset >= len(raw)-2:
        return {"media"}
    if re.search(rb"\xff(?!\x00)", raw[offset:-2]):
        return {"media"}
    return set()


def check_gallery_directory():
    """Check ignored siblings too. Never follow links or open unknown media."""
    fd = os.open(ROOT / "gallery", os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if {"gallery/" + name for name in os.listdir(fd)} != set(GALLERY):
            raise ValueError("unexpected gallery inventory")
    finally:
        os.close(fd)


def path_issue(name):
    """Classify before opening any stream, including historical blobs."""
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\\" in name or not name.isprintable():
        return "unsafe-path"
    if name in FIXED or name in GALLERY:
        return None
    lower = name.casefold()
    if lower.startswith("registry/"):
        return "research-registry"
    if SENSITIVE.search(lower):
        return "credential-file"
    extensions = set(lower.split("/")[-1].split(".")[1:])
    for category, suffixes in GROUPS.items():
        if extensions.intersection(suffixes.split()):
            return category
    if parts[-1] == ".gitkeep":
        return None  # Size must be zero, even in history.
    if any(p in {"private", "media", "data", "weights", "checkpoints", "local", "datasets"}
           for p in lower.split("/")[:-1]) and not lower.startswith("research/datasets/"):
        return "private-directory"
    if lower.endswith(".json") and any(x in lower for x in ("labels", "dataset", "annotations")):
        return "dataset"
    if not SOURCE.fullmatch(name):
        return "unapproved-path"
    return None


PATTERNS = {
    "research-record": (
        r"\bBC-V2-[BR]\d{2}\b|\bhistorical_hbb_map\d+|"
        r'"training_run"\s*:\s*"\d{8}_\d{6}"'
    ),
    "personal-path": r"(?:/(?:home|users|media|mnt|root)/|[a-z]:/+users/+)[^/\s]+",
    "email": r"[\w.+-]{1,100}@[\w.-]{1,150}\.[a-z]{2,}",
    "credential": (
        r"(?:-----BEGIN [^-\n]{0,40}PRIVATE KEY-----|"
        r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\b(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{16,}|"
        r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}|\bbearer\s+[\w.~-]{6,}|"
        r"://[^/\s:@]+:[^/\s@]+@|"
        r"\b(?:[\w-]*[_-])?(?:passw(?:or)?d|pwd|(?:access|refresh|auth|id)?token|secret|"
        r"api[-_]?key|access[-_]?key(?:_id)?|authorization|clientsecret|private[-_]?key)"
        r"""["']?\s*[:=]\s*["']?[^\s"'{},;]+)"""
    ),
    "embedded-media": (
        r"data\s*:\s*(?:(?:image|audio|video)/|[^,\n]{0,100};\s*base64\s*,)|"
        r"(?:iVBORw0KGgo|/9j/4|R0lGOD|UklGR|T2dnUw|SUQzBA)[a-z0-9+/]{4,}|"
        r"<\s*(?:img|audio|video|source|embed|object|iframe)\b|"
        r"[a-z0-9+/=_-]{256}|(?:[a-z0-9+/]{60,80}\r?\n){4}|(?:\\x[0-9a-f]{2}){24}"
    ),
    "lfs-pointer": r"version\s+https?://(?:git-lfs\.github\.com/spec|hawser\.github\.com)/v1",
    "dataset-or-weights": (
        r'"(?:annotations|training_data|state_dict|model_weights|weights|samples|records|dataset|images)"\s*:\s*[\[{]|'
        r"(?:\d{1,3}\s*,\s*){100}"
    ),
}
RULES = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}


def content_issues(name, raw):
    if name in GALLERY:
        return gallery_issues(name, raw)
    if len(raw) > LIMIT:
        return {"oversize"}
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return {"binary"}
    if any(ord(c) < 32 and c not in "\r\n\t" for c in text) or text.startswith(
        ("PK\x03", "RIFF", "GIF87a", "GIF89a", "OggS", "ID3", "%PDF-", "BM\x00")
    ):
        return {"binary"}
    # Also inspect escaped JSON strings and common URL/HTML encodings.
    issues = set()
    if name.endswith(".json"):
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError):
            issues.add("invalid-json")
        else:
            if not isinstance(obj, dict):
                issues.add("unexpected-json")
            elif name.startswith("registry/models/") and obj.get("source_node") not in ("node-a", "node-b"):
                issues.add("device-identity")
    normalized = unicodedata.normalize("NFKC", html.unescape(unquote(text)))
    normalized = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), normalized)
    normalized = normalized.replace("\\/", "/").replace("\\", "/")
    # Preserve protocol separators for URL and LFS detection.
    normalized = re.sub(r"(?<!:)/{2,}", "/", normalized)
    for category, rule in RULES.items():
        if rule.search(text) or (normalized != text and rule.search(normalized)):
            issues.add(category)
    return issues


# A future reviewed change may pin SHA-256 of the exact UTF-8 "Name <address>".
# Never derive approval from the checkout, process environment or Git configuration.
APPROVED_IDENTITY_SHA256 = "e7d8ddb889dc94c0985fb72ff8367ea15083ed2670f0336c5751be262f15e1c6"
IDENTITY = re.compile(
    rb"(Mohammad Reza Rashidi <(?:[1-9][0-9]*\+)?[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*"
    rb"@users\.noreply\.github\.com>) [0-9]+ [+-][0-9]{4}"
)


def commit_issues(raw):
    """Only exempt two pinned addresses in a canonical unsigned commit."""
    issues = content_issues("", raw)
    if len(raw) > LIMIT:
        return issues
    header, separator, message = raw.partition(b"\n\n")
    lines = header.split(b"\n")
    # Keep tags, message text, malformed commits and unknown headers fail-closed.
    if (not separator or len(lines) < 3 or
            not re.fullmatch(rb"tree (?:[0-9a-f]{40}|[0-9a-f]{64})", lines[0]) or
            any(not re.fullmatch(rb"parent (?:[0-9a-f]{40}|[0-9a-f]{64})", line)
                for line in lines[1:-2])):
        return issues | {"commit-headers"}

    for field, line in zip((b"author ", b"committer "), lines[-2:]):
        match = IDENTITY.fullmatch(line.removeprefix(field))
        if (not line.startswith(field) or not match or
                hashlib.sha256(match[1]).hexdigest() != APPROVED_IDENTITY_SHA256):
            return issues | {"commit-identity"}

    # Both headers contain only the pinned identity and numeric Git timestamps.
    # Preserve all other findings on the original bytes and scan the full body.
    return (issues - {"email"}) | content_issues("", message)


def git(*args):
    # No inherited authentication variables, credential helpers, network or hooks.
    env = dict(PATH=os.defpath, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="")
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True,
    )
    # Git can warn and silently omit broken refs even on exit 0.
    if result.stderr:
        raise ValueError("Git diagnostic")
    result.check_returncode()
    return result.stdout


def git_path(name):
    return ROOT / os.fsdecode(git("rev-parse", "--git-path", name).removesuffix(b"\n"))


def verify_loose_refs(directory, prefix, refs):
    # for-each-ref can silently skip dangling symbolic refs. Do not follow links
    # or accept a partial listing when the files backend is inaccessible.
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("invalid refs directory")
    with os.scandir(directory) as entries:
        for entry in entries:
            name = prefix + os.fsencode(entry.name)
            if entry.is_dir(follow_symlinks=False):
                verify_loose_refs(Path(entry.path), name + b"/", refs)
            elif not entry.is_file(follow_symlinks=False) or name not in refs:
                raise ValueError("unresolved loose ref")


def history_roots(refs):
    """Omit HEAD only for a direct symbolic reference to an absent local branch."""
    verify_loose_refs(git_path("refs"), b"refs/", refs)
    try:
        target = git("symbolic-ref", "-q", "HEAD").removesuffix(b"\n")
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        # Detached HEAD must still resolve, even when no ref retains it.
        return ("--all", "HEAD")
    if target in refs:
        return ("--all", "HEAD")
    if not target.startswith(b"refs/heads/"):
        raise ValueError("unexpected HEAD target")
    git("check-ref-format", target)
    # Older Git follows symbolic chains and lacks show-ref --exists.
    # Confirm the direct target and distinguish absence from unreadable refs.
    head = git_path("HEAD")
    if not stat.S_ISREG(head.lstat().st_mode) or head.read_bytes().removesuffix(b"\n") != b"ref: " + target:
        raise ValueError("indirect or invalid HEAD")
    branch = git_path(target)
    try:
        branch.lstat()
    except FileNotFoundError:
        return ("--all",)
    raise ValueError("unresolved branch")


def work_bytes(name):
    """Only regular, singly linked files, with no symlink in any component."""
    fd = os.open(ROOT, os.O_DIRECTORY)
    try:
        parts = name.split("/")
        for part in parts[:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        info = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe file")
        if info.st_size > byte_limit(name) or (parts[-1] == ".gitkeep" and info.st_size):
            raise ValueError("size policy")
        with os.fdopen(os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                               dir_fd=fd), "rb") as stream:
            actual = os.fstat(stream.fileno())
            if not os.path.samestat(info, actual) or actual.st_nlink != 1:
                raise ValueError("file changed")
            return stream.read(byte_limit(name) + 1)
    finally:
        os.close(fd)


def object_bytes(oid, kind, name):
    size = int(git("cat-file", "-s", oid))
    if size > byte_limit(name) or (name.endswith(".gitkeep") and size):
        raise ValueError("size policy")
    return git("cat-file", kind, oid)


def inspect_file(name, mode="100644", oid=None):
    reason = path_issue(name)
    if reason:
        return {reason}
    if mode not in ("100644", "100755") or (name in GALLERY and mode != "100644"):
        return {"link-or-unsupported-mode"}
    try:
        raw = work_bytes(name) if oid is None else object_bytes(oid, "blob", name)
    except (OSError, ValueError):
        return {"unreadable-link-or-size"}
    if name.endswith(".gitkeep") and raw:
        return {"nonempty-marker"}
    return content_issues(name, raw)


def names(*args):
    return [os.fsdecode(p) for p in git(*args).split(b"\0") if p]


def entries(*args):
    for line in names(*args):
        header, name = line.split("\t", 1)
        mode, middle, last = header.split()
        if args[0] == "ls-files":
            yield name, mode if last == "0" else "conflict", middle
        else:
            yield name, mode, last


def label(name):
    if name in FIXED:
        return name
    # Paths may themselves contain identifiers. Never print arbitrary filenames.
    return "path#" + hashlib.sha256(os.fsencode(name)).hexdigest()[:12]


class Audit:
    def __init__(self):
        self.blocked = False
        self.counts = dict(tracked=0, untracked=0, candidate=0, index=0, staged=0,
                           history=0, metadata=0)

    def record(self, scope, location, issues):
        self.counts[scope] += 1
        if issues:
            self.blocked = True
            print("BLOCK", scope, location, ", ".join(sorted(issues)))

    def current(self, extra):
        # Older history and synthetic fixture checkouts have no gallery.
        if (ROOT / "tools/demo/gallery.py").exists() or os.path.lexists(ROOT / "gallery"):
            check_gallery_directory()
        changed = set(names("diff", "--cached", "--no-ext-diff", "--no-textconv",
                            "--no-renames", "--name-only", "--diff-filter=d", "-z"))
        for name, mode, oid in entries("ls-files", "--stage", "-z"):
            where = label(name)
            self.record("tracked", where, inspect_file(name))
            findings = inspect_file(name, mode, oid)
            self.record("index", where, findings)
            if name in changed:
                self.record("staged", where, findings)
        for name in names("ls-files", "--others", "--exclude-standard", "-z"):
            self.record("untracked", label(name), inspect_file(name))
        for name in extra:
            self.record("candidate", label(name), inspect_file(name))

    def history(self):
        if git("rev-parse", "--is-shallow-repository").strip() != b"false":
            raise ValueError("incomplete history")
        # Inspect annotated tags too. A direct reference to a blob/tree has no
        # trustworthy publication filename, so block it without reading it.
        refs = set()
        for line in git("for-each-ref", "--format=%(objectname) %(refname)").splitlines():
            oid_bytes, ref = line.split(b" ", 1)
            refs.add(ref)
            oid = oid_bytes.decode("ascii")
            kind = git("cat-file", "-t", oid).strip()
            while kind == b"tag":
                raw = object_bytes(oid, "tag", "")
                self.record("metadata", oid[:12], content_issues("", raw))
                oid = raw.splitlines()[0].split()[1].decode()
                kind = git("cat-file", "-t", oid).strip()
            if kind != b"commit":
                self.record("history", oid[:12], {"non-commit-ref"})
        seen = set()
        for commit in git("rev-list", *history_roots(refs)).decode().splitlines():
            raw = object_bytes(commit, "commit", "")
            self.record("metadata", commit[:12], commit_issues(raw))
            for name, mode, oid in entries("ls-tree", "-r", "-z", commit):
                key = (name, mode, oid)
                if key not in seen:
                    seen.add(key)
                    self.record("history", commit[:12]+"/"+label(name), inspect_file(*key))


def main(extra=()):
    audit = Audit()
    try:
        if git("rev-parse", "--show-toplevel").rstrip(b"\n") != os.fsencode(ROOT):
            raise ValueError("checkout mismatch")
        audit.current(extra)
        audit.history()
    except (OSError, ValueError, subprocess.SubprocessError, IndexError, RecursionError):
        print("INCOMPLETE — Git or file inspection failed. Publication blocked.")
        return 2
    print("Checked", " ".join(f"{key}={value}" for key, value in audit.counts.items()))
    print("BLOCKED" if audit.blocked else "No findings. Manual review required.")
    return int(audit.blocked)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
