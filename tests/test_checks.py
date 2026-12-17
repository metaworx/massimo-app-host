#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 The Massimo Authors
"""Tests of check_folder.py and check_site.py: a folder as the host's build
makes it passes, and each way it can be wrong is found; a local server stands
for the published site, with its redirect, its wrong type and its stale bytes.

    python3 tests/test_checks.py
"""
import copy
import hashlib
import http.server
import json
import os
import shutil
import tempfile
import threading
import unittest

import check_folder
import check_site

# The tests make the checks fail on purpose: those lines are plain output here,
# never the error annotations of the workflow run that runs the tests.
os.environ.pop("GITHUB_ACTIONS", None)

# Fingerprints made up for the tests, distinct, in Android's form.
APP = ":".join(f"{(i * 7 + 1) % 256:02X}" for i in range(32))
PLAY = ":".join(f"{(i * 11 + 3) % 256:02X}" for i in range(32))
ROLLING = ":".join(f"{(i * 13 + 5) % 256:02X}" for i in range(32))


def statement(package, *fps):
    return {
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {"namespace": "android_app", "package_name": package, "sha256_cert_fingerprints": list(fps)},
    }


def assetlinks(release=(APP, PLAY)):
    return [statement(check_folder.RELEASE, *release), statement(check_folder.NIGHTLY, ROLLING)]


def write(folder, rel, data):
    path = os.path.join(folder, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w" if isinstance(data, str) else "wb") as f:
        f.write(data)


def make(folder, links=None):
    """The folder of a good build."""
    for rel in ("index.html", "add.html", "add.js", "app-host.css", "privacy.html"):
        write(folder, rel, f"content of {rel}\n")
    write(folder, "CNAME", "app.massimo.metaworx.ch\n")
    write(folder, ".nojekyll", "")
    write(folder, ".well-known/assetlinks.json", json.dumps(assetlinks() if links is None else links))


class FolderTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def test_good_folder_passes_without_warning(self):
        make(self.dir)
        self.assertEqual(check_folder.check(self.dir), ([], []))

    def test_missing_play_certificate_is_a_warning_not_an_error(self):
        make(self.dir, assetlinks(release=(APP,)))
        errors, warnings = check_folder.check(self.dir)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("Google Play", warnings[0])

    def test_missing_file(self):
        make(self.dir)
        os.remove(os.path.join(self.dir, "privacy.html"))
        self.assertIn("privacy.html is missing", check_folder.check(self.dir)[0])

    def test_missing_assetlinks(self):
        make(self.dir)
        os.remove(os.path.join(self.dir, ".well-known/assetlinks.json"))
        self.assertIn(".well-known/assetlinks.json is missing", check_folder.check(self.dir)[0])

    def test_extra_file(self):
        make(self.dir)
        write(self.dir, "notes.txt", "x")
        self.assertIn("notes.txt is not a file the host serves", check_folder.check(self.dir)[0])

    def test_link(self):
        make(self.dir)
        os.symlink("/etc/hostname", os.path.join(self.dir, "link.txt"))
        self.assertIn("link.txt is a link or a special file", check_folder.check(self.dir)[0])

    def test_empty_file_but_nojekyll(self):
        make(self.dir)
        write(self.dir, "add.js", "")
        self.assertEqual(check_folder.check(self.dir)[0], ["add.js is empty"])

    def test_wrong_cname(self):
        for text in ("app.massimo.example.invalid\n", "app.massimo.metaworx.ch", "app.massimo.metaworx.ch\n\n"):
            make(self.dir)
            write(self.dir, "CNAME", text)
            self.assertEqual(len(check_folder.check(self.dir)[0]), 1, text)

    def test_assetlinks_is_not_json(self):
        make(self.dir)
        write(self.dir, ".well-known/assetlinks.json", "[{")
        self.assertIn("is no JSON", check_folder.check(self.dir)[0][0])

    def test_assetlinks_shapes(self):
        good = assetlinks()
        cases = {}
        wrong = copy.deepcopy(good)
        wrong[0]["target"]["package_name"] = "com.example.invalid"
        cases["a package that is not the app's"] = wrong
        wrong = copy.deepcopy(good)
        wrong[0]["relation"] = ["delegate_permission/common.get_login_creds"]
        cases["another relation"] = wrong
        wrong = copy.deepcopy(good)
        wrong[0]["target"]["namespace"] = "web"
        cases["another namespace"] = wrong
        wrong = copy.deepcopy(good)
        wrong[0]["target"]["sha256_cert_fingerprints"] = []
        cases["no fingerprint"] = wrong
        wrong = copy.deepcopy(good)
        wrong[0]["target"]["extra"] = 1
        cases["an unknown key"] = wrong
        cases["no nightly"] = good[:1]
        cases["no release"] = good[1:]
        cases["a package twice"] = good + good[:1]
        cases["an empty list"] = []
        cases["an object"] = {"relation": []}
        for name, links in cases.items():
            with self.subTest(name):
                write(self.dir, ".well-known/assetlinks.json", json.dumps(links))
                make_rest = [r for r in ("index.html", "add.html", "add.js", "app-host.css", "privacy.html", "CNAME", ".nojekyll")]
                for rel in make_rest:
                    write(self.dir, rel, "x\n" if rel != "CNAME" else "app.massimo.metaworx.ch\n")
                self.assertNotEqual(check_folder.check(self.dir)[0], [])

    def test_bad_fingerprints(self):
        for bad in (
            "",
            "<sha256>",
            APP.lower(),
            APP.replace(":", ""),
            APP[:-3],
            APP + ":00",
            "ZZ" + APP[2:],
        ):
            with self.subTest(bad):
                make(self.dir, assetlinks(release=(bad, PLAY)))
                self.assertNotEqual(check_folder.check(self.dir)[0], [])

    def test_a_certificate_for_two_packages_or_twice(self):
        make(self.dir, [statement(check_folder.RELEASE, APP, APP), statement(check_folder.NIGHTLY, ROLLING)])
        self.assertNotEqual(check_folder.check(self.dir)[0], [])
        make(self.dir, [statement(check_folder.RELEASE, APP), statement(check_folder.NIGHTLY, APP)])
        self.assertNotEqual(check_folder.check(self.dir)[0], [])

    def test_no_folder(self):
        self.assertNotEqual(check_folder.check(os.path.join(self.dir, "none"))[0], [])

    def test_manifest_hashes_each_file(self):
        make(self.dir)
        m = check_folder.manifest(self.dir)
        self.assertEqual(set(m), check_folder.FILES)
        self.assertEqual(m["add.js"], hashlib.sha256(b"content of add.js\n").hexdigest())

    def test_main_writes_the_manifest_and_exits_by_the_result(self):
        make(self.dir)
        out = os.path.join(self.dir + "-manifest.json")
        self.addCleanup(lambda: os.path.exists(out) and os.remove(out))
        self.assertEqual(check_folder.main(["x", self.dir, "--manifest", out]), 0)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(json.load(f), check_folder.manifest(self.dir))
        os.remove(os.path.join(self.dir, "CNAME"))
        self.assertEqual(check_folder.main(["x", self.dir]), 1)
        self.assertEqual(check_folder.main(["x"]), 2)


class Site(http.server.BaseHTTPRequestHandler):
    """A site that answers as the test's `mode` says."""

    routes = {}
    mode = {}

    def do_GET(self):  # noqa: N802
        mode = self.mode.get(self.path)
        if mode == "redirect":
            self.send_response(301)
            self.send_header("Location", "https://example.invalid" + self.path)
            self.end_headers()
            return
        if self.path not in self.routes or mode == "missing":
            self.send_response(404)
            self.end_headers()
            return
        ctype, body = self.routes[self.path]
        if mode == "type":
            ctype = "text/plain"
        if mode == "stale":
            body = b"old"
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class SiteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        make(self.dir)
        self.manifest = check_folder.manifest(self.dir)
        types = {p: t[0] for p, (_, t) in check_site.PAGES.items()}

        class Handler(Site):
            pass

        Handler.mode = {}
        Handler.routes = {}
        for path, (name, _) in check_site.PAGES.items():
            with open(os.path.join(self.dir, name), "rb") as f:
                Handler.routes[path] = (types[path], f.read())
        self.handler = Handler
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_right_site(self):
        self.assertEqual(check_site.problems(self.base, self.manifest), [])

    def test_each_way_to_be_wrong(self):
        for mode, word in (("redirect", "redirected"), ("missing", "answered 404"), ("type", "content type"), ("stale", "not the bytes")):
            for path in check_site.PAGES:
                with self.subTest(mode=mode, path=path):
                    self.handler.mode = {path: mode}
                    found = check_site.problems(self.base, self.manifest)
                    self.assertEqual(len(found), 1, found)
                    self.assertIn(path, found[0])
                    self.assertIn(word, found[0])

    def test_no_answer(self):
        self.server.shutdown()
        self.server.server_close()
        found = check_site.problems(self.base, self.manifest)
        self.assertEqual(len(found), len(check_site.PAGES))
        self.assertIn("no answer", found[0])

    def test_main_exit_codes(self):
        path = self.dir + "-manifest.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.manifest, f)
        self.addCleanup(os.remove, path)
        self.assertEqual(check_site.main(["x", path, "--base", self.base, "--wait", "0"]), 0)
        self.handler.mode = {"/add": "redirect"}
        self.assertEqual(check_site.main(["x", path, "--base", self.base, "--wait", "0"]), 1)

    def test_main_waits_for_a_site_that_catches_up(self):
        path = self.dir + "-manifest.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.manifest, f)
        self.addCleanup(os.remove, path)
        self.handler.mode = {"/add": "stale"}
        threading.Timer(1.0, lambda: self.handler.mode.clear()).start()
        self.assertEqual(check_site.main(["x", path, "--base", self.base, "--wait", "20", "--interval", "0.5"]), 0)


if __name__ == "__main__":
    unittest.main()
