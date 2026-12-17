#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 The Massimo Authors
"""Checks the published site: each file answers 200 with its content type,
without a redirect, and with the bytes that were published.

    check_site.py <manifest.json> [--base https://app.massimo.metaworx.ch]
                  [--wait <seconds>] [--interval <seconds>]

Android verifies assetlinks.json only where it is served without a redirect,
and the app's links open /add by the same host. GitHub Pages may answer with the
previous deployment for a while, so a check that fails is repeated every
--interval seconds (default 10) until --wait (default 300) has passed.

The manifest is check_folder.py's. Exit 0: all is as published; 1: it is not.
"""
import hashlib
import http.client
import json
import os
import sys
import time
import urllib.parse

BASE = "https://app.massimo.metaworx.ch"
# path -> (file of the folder, content types accepted)
PAGES = {
    "/": ("index.html", ("text/html",)),
    "/add": ("add.html", ("text/html",)),
    "/privacy": ("privacy.html", ("text/html",)),
    "/.well-known/assetlinks.json": (".well-known/assetlinks.json", ("application/json",)),
    "/add.js": ("add.js", ("text/javascript", "application/javascript")),
    "/app-host.css": ("app-host.css", ("text/css",)),
}


def fetch(base, path, timeout=20):
    """(status, content type, body, location) of a GET that follows nothing."""
    u = urllib.parse.urlsplit(base)
    cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = cls(u.hostname, u.port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"User-Agent": "massimo-app-host-check", "Accept": "*/*"})
        resp = conn.getresponse()
        body = resp.read(4 << 20)
        ctype = (resp.getheader("Content-Type") or "").split(";")[0].strip().lower()
        return resp.status, ctype, body, resp.getheader("Location")
    finally:
        conn.close()


def problems(base, manifest):
    """What is wrong with the site at base, as lines; none where it is right."""
    out = []
    for path, (name, types) in PAGES.items():
        try:
            status, ctype, body, location = fetch(base, path)
        except (OSError, http.client.HTTPException) as err:
            out.append(f"{base}{path}: no answer ({err})")
            continue
        if 300 <= status < 400:
            out.append(f"{base}{path}: redirected ({status}) to {location}")
        elif status != 200:
            out.append(f"{base}{path}: answered {status}, not 200")
        elif ctype not in types:
            out.append(f"{base}{path}: content type {ctype or 'none'}, not {' or '.join(types)}")
        elif hashlib.sha256(body).hexdigest() != manifest.get(name):
            out.append(f"{base}{path}: not the bytes of {name} that were published")
    return out


def main(argv):
    args = argv[1:]

    def option(name, default):
        if name in args:
            i = args.index(name)
            if i + 1 >= len(args):
                raise SystemExit(__doc__)
            value = args[i + 1]
            del args[i : i + 2]
            return value
        return default

    base = option("--base", BASE).rstrip("/")
    wait = float(option("--wait", "300"))
    interval = float(option("--interval", "10"))
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    with open(args[0], encoding="utf-8") as f:
        manifest = json.load(f)
    deadline = time.monotonic() + wait
    while True:
        found = problems(base, manifest)
        if not found:
            print(f"{base} answers 200 with the right type and bytes, without a redirect: {', '.join(PAGES)}")
            return 0
        if time.monotonic() >= deadline:
            for line in found:
                print(f"::error::{line}" if os.environ.get("GITHUB_ACTIONS") == "true" else f"error: {line}")
            return 1
        time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
