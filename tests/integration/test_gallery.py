"""Synthetic gallery fixtures. No dependency on real photographs or private storage."""
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from babycare.cli import serving
from babycare.core.config import HOST
from babycare.dashboard.server import page
from tools.demo import gallery
from tools.validation import publication_audit as audit


NAME = "gallery/plate-01.jpg"
# Marker-only test data. Synthetic stub for the independent metadata guard.
HEADER = bytes.fromhex("ffd8ffe000104a46494600010100000100010000")
STUB = HEADER + b"".join(bytes((255, m, 0, 2)) for m in
                         (219, 219, 192, 196, 196, 196, 196, 218)) + b"x\xff\xd9"


def pin(data):
    return len(data), sha256(data).hexdigest()


class GalleryPolicy(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(audit, "ROOT", root))
        self.enterContext(patch.object(audit, "GALLERY", {NAME: pin(STUB)}))
        self.path = root / NAME
        self.path.parent.mkdir()
        self.path.write_bytes(STUB)

    def test_exact_name_and_bytes(self):
        self.assertFalse(audit.inspect_file(NAME))
        self.assertEqual(gallery.image_bytes(NAME), STUB)
        self.path.write_bytes(STUB[:-3]+b"z"+STUB[-2:])
        self.assertIn("media", audit.inspect_file(NAME))
        with self.assertRaises(ValueError):
            gallery.image_bytes(NAME)

    def test_metadata_even_with_changed_pin(self):
        for marker in (225, 226, 237, 254):
            data = HEADER + bytes((255, marker, 0, 4, 33, 33)) + STUB[len(HEADER):]
            audit.GALLERY[NAME] = pin(data)
            self.assertIn("media", audit.content_issues(NAME, data))
        for data in (STUB+b"x", STUB[:-2]+b"\xff\xe1xx"+STUB[-2:], STUB[1:]):
            audit.GALLERY[NAME] = pin(data)
            self.assertTrue(audit.content_issues(NAME, data))

    def test_paths_rejected_before_open(self):
        with patch.object(audit, "work_bytes") as disk, patch.object(audit, "object_bytes") as blob:
            for name in ("gallery/extra.jpg", "gallery/plate-01.png", NAME.upper(),
                         "/"+NAME, "./"+NAME, "gallery/../"+NAME, NAME+".py",
                         "gallery//plate-01.jpg", NAME.replace("/", chr(92)), NAME+"?x"):
                self.assertTrue(audit.inspect_file(name))
                self.assertTrue(audit.inspect_file(name, oid="stub"))
                with self.assertRaises(ValueError):
                    gallery.image_bytes(name)
            for mode in ("100755", "120000", "160000", "conflict"):
                self.assertTrue(audit.inspect_file(NAME, mode, "stub"))
            disk.assert_not_called()
            blob.assert_not_called()

    def test_links_and_missing(self):
        duplicate = self.path.with_name("extra.jpg")
        duplicate.hardlink_to(self.path)
        self.assertTrue(audit.inspect_file(NAME))
        self.path.unlink()
        self.assertTrue(audit.inspect_file(NAME))
        self.path.symlink_to(duplicate)
        self.assertTrue(audit.inspect_file(NAME))
        with self.assertRaises((ValueError, OSError)):
            gallery.image_bytes(NAME)

    def test_ignored_sibling_and_incomplete_selection(self):
        audit.check_gallery_directory()
        extra = self.path.parent / "other.png"
        extra.touch()
        with self.assertRaises(ValueError):
            audit.check_gallery_directory()
        extra.unlink()
        self.path.unlink()
        with self.assertRaises(ValueError):
            audit.check_gallery_directory()

    def test_index_and_historical_bytes(self):
        with patch.object(audit, "object_bytes", return_value=STUB):
            self.assertFalse(audit.inspect_file(NAME, oid="stub"))
        with patch.object(audit, "object_bytes", return_value=b"other"):
            self.assertTrue(audit.inspect_file(NAME, oid="stub"))
        self.assertEqual(audit.byte_limit("other.jpg"), audit.LIMIT)
        self.assertTrue(audit.content_issues("README.md", STUB))


class GalleryDashboard(unittest.TestCase):
    def test_source_only(self):
        self.assertEqual(len(gallery.PLATES), 16)
        self.assertEqual(sum(len(row[2]) for row in gallery.PLATES), 112)
        self.assertEqual(tuple(audit.GALLERY), tuple(row[0] for row in gallery.PLATES))
        self.assertTrue(all(size <= 2_000_000 for size, _ in audit.GALLERY.values()))
        self.assertTrue(all(audit.path_issue(n) is None for n in audit.GALLERY))
        for text in (page(), page([])):
            self.assertNotIn("plate-01.jpg", text)
            self.assertNotIn('id="platesButton"', text)
            self.assertNotIn("img-src", text)

    def test_isolated_view(self):
        html = gallery.dashboard().decode()
        for value in ("Real YOLOv5m-OBB V2 inference", "Checkpoint: best.pt",
                      "Precomputed predictions", "Research demonstration only",
                      "plateLegend", "platePrev", "plateNext", "plateRail", "plateDialog",
                      "img-src 'self'", "connect-src 'none'", "SIMULATION ONLY"):
            self.assertIn(value, html)
        for value in ("last.pt", "approval.json", "IMAGES.sha256", "frame-", "innerHTML"):
            self.assertNotIn(value, html)
        self.assertNotIn("plate-01.jpg", html.split("const frames=")[1].split("const palette=")[0])

    def test_measurement_contract(self):
        with patch.object(audit, "check_gallery_directory"), patch.object(gallery, "image_bytes"):
            gallery.verify()
            for row in ((NAME, -1, ((0, 0.4),)), (NAME, 10, ((8, 0.4),)),
                        (NAME, 10, ((1, float("nan")),)), ("extra.jpg", 10, ((1, 0.4),))):
                with patch.object(gallery, "PLATES", (row, *gallery.PLATES[1:])):
                    with self.assertRaises(ValueError):
                        gallery.verify()

    def test_local_routes(self):
        with patch.object(gallery, "verify"), patch.object(gallery, "image_bytes", return_value=STUB) as get:
            with serving(gallery.open_server()) as server:
                def request(path, headers=None):
                    client = HTTPConnection(HOST, server.server_port, timeout=4)
                    try:
                        client.request("GET", path, headers=headers or {})
                        response = client.getresponse()
                        return response.status, response.read(), response.getheader("Cache-Control")
                    finally:
                        client.close()
                prefix = server.prefix
                for path in ("/", "/state", "/"+NAME, prefix+"other.jpg", prefix+"../"+NAME,
                             prefix+NAME+"?x", prefix+NAME+"#x", prefix+"%2e%2e/"+NAME,
                             "/"+prefix+NAME, prefix+"approval.json"):
                    self.assertEqual(request(path)[0], 404)
                for headers in ({"Host": "invalid"}, {"Sec-Fetch-Site": "cross-site"}):
                    self.assertEqual(request(prefix+NAME, headers)[0], 404)
                get.assert_not_called()
                self.assertEqual(request(prefix+NAME), (200, STUB, "no-store"))
                get.side_effect = ValueError()
                self.assertEqual(request(prefix+NAME)[0], 404)
                self.assertEqual(request(prefix)[0], 200)
