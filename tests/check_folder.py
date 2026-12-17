#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 The Massimo Authors
"""Checks the folder the host publishes, before it is published.

    check_folder.py <folder> [--manifest <file>]

The folder is what packaging/app-host/build.sh of metaworx/massimo made. It
must hold exactly the files the host serves, the custom domain in CNAME, and
an assetlinks.json that parses and names only the app's two packages, each
with fingerprints that are SHA-256 fingerprints as Android writes them.

A fingerprint this script cannot know is never invented or required: where the
app's release package carries one certificate only, it warns, since Google
Play's app signing certificate (and F-Droid's, where it signs itself) is the
owner's and then missing. --manifest writes the SHA-256 of every file as JSON,
which check_site.py compares the published site with.

Exit 0: the folder is fine (warnings may be printed); 1: it is not.
"""
import hashlib
import json
import os
import re
import sys

HOST = "app.massimo.metaworx.ch"
RELEASE = "ch.metaworx.massimo"
NIGHTLY = "ch.metaworx.massimo.nightly"
FILES = {
    "CNAME",
    ".nojekyll",
    "index.html",
    "add.html",
    "add.js",
    "app-host.css",
    "privacy.html",
    ".well-known/assetlinks.json",
}
EMPTY_OK = {".nojekyll"}
RELATION = ["delegate_permission/common.handle_all_urls"]
FINGERPRINT = re.compile(r"^[0-9A-F]{2}(?::[0-9A-F]{2}){31}$")


def files_of(folder):
    """The files under folder as relative paths with "/", a link or a special
    file among them; the second list holds those that are none of a file."""
    found, odd = set(), []
    for top, dirs, names in os.walk(folder, followlinks=False):
        for name in dirs + names:
            path = os.path.join(top, name)
            rel = os.path.relpath(path, folder).replace(os.sep, "/")
            if os.path.islink(path) or not (os.path.isdir(path) or os.path.isfile(path)):
                odd.append(rel)
            elif os.path.isfile(path):
                found.add(rel)
    return found, odd


def check_assetlinks(text):
    """The errors and warnings of assetlinks.json's text."""
    errors, warnings = [], []
    try:
        statements = json.loads(text)
    except ValueError as err:
        return [f"assetlinks.json is no JSON: {err}"], warnings
    if not isinstance(statements, list) or not statements:
        return ["assetlinks.json is not a list of statements"], warnings
    seen = {}
    every = []
    for n, st in enumerate(statements, 1):
        where = f"assetlinks.json statement {n}"
        if not isinstance(st, dict) or set(st) != {"relation", "target"}:
            errors.append(f"{where}: not exactly a relation and a target")
            continue
        target = st["target"]
        if st["relation"] != RELATION:
            errors.append(f"{where}: the relation is not {RELATION}")
        if not isinstance(target, dict) or set(target) != {"namespace", "package_name", "sha256_cert_fingerprints"}:
            errors.append(f"{where}: the target is not exactly a namespace, a package and its fingerprints")
            continue
        if target["namespace"] != "android_app":
            errors.append(f"{where}: the namespace is not android_app")
        package = target["package_name"]
        if package not in (RELEASE, NIGHTLY):
            errors.append(f"{where}: the package {package!r} is not the app's ({RELEASE} or {NIGHTLY})")
            continue
        if package in seen:
            errors.append(f"{where}: {package} is named twice")
        fps = target["sha256_cert_fingerprints"]
        if not isinstance(fps, list) or not fps:
            errors.append(f"{where}: {package} has no fingerprint")
            continue
        for fp in fps:
            if not isinstance(fp, str) or not FINGERPRINT.match(fp):
                errors.append(f"{where}: {fp!r} is no SHA-256 fingerprint (32 upper-case hex bytes with colons)")
        if len(set(fps)) != len(fps):
            errors.append(f"{where}: {package} repeats a fingerprint")
        seen[package] = fps
        every += [(package, fp) for fp in fps if isinstance(fp, str)]
    for package in (RELEASE, NIGHTLY):
        if package not in seen:
            errors.append(f"assetlinks.json does not name {package}")
    keys = [fp for _, fp in every]
    if len(set(keys)) != len(keys):
        errors.append("assetlinks.json names one certificate for more than one package or twice")
    if not errors and len(seen[RELEASE]) < 2:
        warnings.append(
            f"{RELEASE} has one certificate only: Google Play's app signing certificate is not in the file "
            "(nor F-Droid's, where it signs itself), so the app from Play does not open the host's links; "
            "both are the owner's"
        )
    return errors, warnings


def check(folder):
    """The errors and the warnings of a folder."""
    if not os.path.isdir(folder):
        return [f"{folder} is no folder"], []
    errors, warnings = [], []
    found, odd = files_of(folder)
    errors += [f"{rel} is a link or a special file" for rel in sorted(odd)]
    errors += [f"{rel} is missing" for rel in sorted(FILES - found)]
    errors += [f"{rel} is not a file the host serves" for rel in sorted(found - FILES)]
    for rel in sorted(found & FILES):
        size = os.path.getsize(os.path.join(folder, rel))
        if size == 0 and rel not in EMPTY_OK:
            errors.append(f"{rel} is empty")
        if size > 1 << 20:
            errors.append(f"{rel} is larger than 1 MiB")
    if "CNAME" in found:
        with open(os.path.join(folder, "CNAME"), encoding="utf-8", errors="replace") as f:
            if f.read() != HOST + "\n":
                errors.append(f"CNAME is not exactly {HOST} and a newline")
    if ".well-known/assetlinks.json" in found:
        with open(os.path.join(folder, ".well-known/assetlinks.json"), encoding="utf-8", errors="replace") as f:
            e, w = check_assetlinks(f.read())
        errors += e
        warnings += w
    return errors, warnings


def manifest(folder):
    """The SHA-256 of each file of the folder, by its path."""
    out = {}
    for rel in sorted(files_of(folder)[0]):
        with open(os.path.join(folder, rel), "rb") as f:
            out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


def say(kind, text):
    """One line of output, an annotation where GitHub Actions reads it."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{kind}::{text}")
    else:
        print(f"{kind}: {text}")


def main(argv):
    args = argv[1:]
    out = None
    if "--manifest" in args:
        i = args.index("--manifest")
        if i + 1 >= len(args):
            print(__doc__, file=sys.stderr)
            return 2
        out = args[i + 1]
        del args[i : i + 2]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    errors, warnings = check(args[0])
    for w in warnings:
        say("warning", w)
    for e in errors:
        say("error", e)
    if errors:
        return 1
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(manifest(args[0]), f, sort_keys=True, separators=(",", ":"))
    print(f"{args[0]} holds the host: {len(FILES)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
