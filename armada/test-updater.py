#!/usr/bin/env python3
"""Offline update transaction and security regression tests."""
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("updater", Path(__file__).with_name("updater.py"))
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)
TAG1 = "bloodborne-armada-20261216-100"
TAG2 = "bloodborne-armada-20261216-200"


def entry(tar, name, data=b"x", mode=0o644):
    i = tarfile.TarInfo(name)
    i.mode, i.size = mode, len(data)
    tar.addfile(i, io.BytesIO(data))


def fixture(path, tag, attack=None):
    base = u.ARCHIVE_ROOT + "/"
    with tarfile.open(path, "w:gz") as t:
        entry(t, base + "release-tag.txt", (tag + "\n").encode())
        entry(t, base + "bloodborne.sh", b"#!/bin/bash\nexit 0\n", 0o755)
        entry(t, base + "updater.py")
        entry(t, base + "app/bin/bb-probe", b"\x7fELF\x02\x01" + b"\0"*12 + b"\xb7\0", 0o755)
        for f in ("app/bin/gpu/libbbgpu.so", "app/bin/gpu/libbbnet20.so", "app/bin/cpu/libbbcpu.so"):
            entry(t, base + f)
        for d in ("game", "aot", "data"):
            i = tarfile.TarInfo(base + d)
            i.type = tarfile.DIRTYPE
            t.addfile(i)
        if attack == "traversal":
            entry(t, base + "../escape")
        if attack == "persistent":
            entry(t, base + "data/bbport.ini", b"bad")
        if attack == "link":
            i = tarfile.TarInfo(base + "outside")
            i.type = tarfile.SYMTYPE
            i.linkname = "/etc/passwd"
            t.addfile(i)


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.install_root = self.root / "install"
        self.install_root.mkdir()
        (self.install_root / "release-tag.txt").write_text(TAG1)
        for n in ("data", "game", "aot"):
            p = self.install_root / n
            p.mkdir()
            (p / "keep").write_text(n)
        self.install = u.Installation(self.install_root)
        self.archive = self.root / u.ARCHIVE
        fixture(self.archive, TAG2)
        self.digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.sums = self.root / u.CHECKSUMS
        self.sums.write_text(self.digest + "  " + u.ARCHIVE + "\n")
        self.rel = (u.version(TAG2), TAG2, {u.ARCHIVE: {"id": 1}, u.CHECKSUMS: {"id": 2}})

    def fake_download(self, asset, path, progress=None):
        data = (self.archive if asset["id"] == 1 else self.sums).read_bytes()
        path.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def test_select_release_filters_and_attempts(self):
        def release(tag):
            return {"tag_name": tag, "published_at": "t",
                    "assets": [{"name": u.ARCHIVE, "id": 1, "state": "uploaded"},
                               {"name": u.CHECKSUMS, "id": 2, "state": "uploaded"}]}
        rows = [release(TAG1), release(TAG2 + "-failed"), release(TAG2),
                release(TAG2 + "-a2"), release("nightly-test"), release(TAG2+"-a3") | {"draft": True}]
        with patch.object(u, "get_json", return_value=rows):
            self.assertEqual(u.latest_release()[1], TAG2+"-a2")

    def test_install_and_rollback_preserve_data(self):
        with patch.object(u, "download", self.fake_download), patch.object(u, "GUI", False):
            self.install.install(self.rel)
        active = self.install.active()
        self.assertEqual(u.stamp(active), TAG2)
        for n in ("data","aot","game"):
            self.assertTrue((active/n).is_symlink())
            self.assertEqual((active/n/"keep").read_text(), n)
        self.assertEqual(self.install.rollback(), self.install_root)
        self.assertEqual(self.install.state["skipped"], TAG2)
        self.assertEqual((self.install_root/"data/keep").read_text(), "data")

    def test_checksum_failure_never_activates(self):
        self.sums.write_text("0"*64 + "  " + u.ARCHIVE + "\n")
        with patch.object(u, "download", self.fake_download), patch.object(u, "GUI", False):
            with self.assertRaisesRegex(ValueError, "SHA256"):
                self.install.install(self.rel)
        self.assertEqual(self.install.active(), self.install_root)
        self.assertEqual(list(self.install.versions.iterdir()), [])

    def test_reject_unsafe_archive(self):
        for attack in ("link","traversal","persistent"):
            fixture(self.archive, TAG2, attack)
            stage = self.root / attack
            stage.mkdir()
            with self.assertRaises(ValueError):
                u.extract_runtime(self.archive, stage, TAG2)
        self.assertFalse((self.root/"escape").exists())
        self.assertEqual((self.install_root/"data/keep").read_text(), "data")

    def test_release_stamp_required(self):
        dest = self.root / "stage"
        dest.mkdir()
        with self.assertRaisesRegex(ValueError, "stamp"):
            u.extract_runtime(self.archive, dest, TAG1)

    def test_public_requests_are_anonymous(self):
        with patch.object(u.OPENER, "open") as opener:
            u.request(u.API + "/releases")
            self.assertIsNone(opener.call_args.args[0].get_header("Authorization"))
            u.request("https://github.com/" + u.REPO + "/releases/download/tag/file",
                      asset=True)
            self.assertIsNone(opener.call_args.args[0].get_header("Authorization"))
            with self.assertRaises(ValueError):
                u.request("https://example.invalid/file", asset=True)

    def test_missing_dialog_does_not_decline_update(self):
        with patch.object(u, "latest_release", return_value=self.rel), \
             patch.object(u, "question", return_value=None), \
             patch.object(self.install, "install") as install:
            u.handle_update(self.install)
            install.assert_called_once_with(self.rel)

    def test_cancel_does_not_suppress_next_offer(self):
        with patch.object(u, "latest_release", return_value=self.rel), \
             patch.object(u, "question", return_value=False) as question, \
             patch.object(self.install, "install") as install:
            u.handle_update(self.install)
            u.handle_update(self.install)
            self.assertEqual(question.call_count, 2)
            install.assert_not_called()
            self.assertNotIn("declined", self.install.state)

    def test_dialog_backend_fallback(self):
        from types import SimpleNamespace
        results = [SimpleNamespace(returncode=1, stderr="Could not connect to display"),
                   SimpleNamespace(returncode=0, stderr="")]
        with patch.object(u, "ui_backends", return_value=["kdialog", "zenity"]), \
             patch.object(u.subprocess, "run", side_effect=results) as run:
            self.assertTrue(u.dialog("question", "Update?"))
            self.assertEqual(run.call_count, 2)

    def test_redirect_does_not_forward_token(self):
        import urllib.request
        req = urllib.request.Request(u.API + "/releases/assets/1")
        req.add_unredirected_header("Authorization", "Bearer secret")
        dele = u.SafeRedirect()
        follow = dele.redirect_request(req, None, 302, "", {}, "https://release-assets.githubusercontent.com/object")
        self.assertIsNone(follow.get_header("Authorization"))
        with self.assertRaises(ValueError):
            dele.redirect_request(req, None, 302, "", {}, "https://evil.example/asset")


if __name__ == "__main__":
    unittest.main()
