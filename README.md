# massimo-app-host

The host of the Massimo Android app's links, <https://app.massimo.metaworx.ch>:
a GitHub Pages site that holds **no pages of its own**.
The pages, their tests and the script that builds the file
`/.well-known/assetlinks.json` are in
[`packaging/app-host/`](https://github.com/metaworx/massimo/tree/main/packaging/app-host)
of [metaworx/massimo](https://github.com/metaworx/massimo);
this repository only publishes them, when its owner runs the workflow.
No key or secret connects the two repositories.

The host exists as a repository of its own because a GitHub Pages
repository has one custom domain, and the project's own site,
<https://massimo.metaworx.ch>, has the other.
That the publishing workflow lives here and not in Massimo is on purpose:
whoever publishes `assetlinks.json` decides which app Android opens the links
in, so anything that could run a workflow on Massimo's `main` must not be able
to name another app.

## What the workflow does

`.github/workflows/publish.yml`, "Publish the app's host", started by hand
(`workflow_dispatch`, from this repository's `main`):

1. **Test the checks** (`tests/test_checks.py`).
2. **Build**: it checks out the public `main` of metaworx/massimo, only
   `packaging/app-host/` and `app/android/signing/`, and runs
   `packaging/app-host/build.sh`, which copies the pages and writes
   `assetlinks.json` from the app's signing certificates. The commit it
   published from is in the run's summary, with the finished
   `assetlinks.json`.
3. **Check the folder** (`tests/check_folder.py`) before anything is
   published: exactly the files the host serves (`index.html` and the others) and no other, no link among
   them, `CNAME` is `app.massimo.metaworx.ch`, and `assetlinks.json` parses and
   names the packages `ch.metaworx.massimo` and `ch.metaworx.massimo.nightly`
   and no other, with fingerprints in Android's form, none twice.
4. **Deploy** it with GitHub Pages (`actions/upload-pages-artifact` with
   `include-hidden-files`, since `.well-known` starts with a dot, then
   `actions/deploy-pages`).
5. **Check the published site** (`tests/check_site.py`): `/`, `/add`, `/privacy`,
   `/.well-known/assetlinks.json`, `/add.js` and `/app-host.css` answer
   `200`, with their content type and **without a redirect** (Android
   verifies `assetlinks.json` only where it is served without one), and with the
   bytes that were deployed. The check repeats for up to five minutes, since
   Pages may still answer with the previous deployment.

The workflow's token is `contents: read`; only the deploy job has
`pages: write` and `id-token: write`. Every action is pinned by its commit.
A push, a schedule or an input never publishes anything by itself.

### Inputs

| Input | Is |
|---|---|
| `play_fingerprint` | the SHA-256 fingerprint of Google Play's app signing certificate, where `fingerprints.txt` in Massimo does not hold it yet |
| `without_play` | publish without Google Play's certificate, a choice made out loud: the app installed from Play then does not open the host's links, and the run warns of it |
| `check_published` | check the live site after the deploy (default on); turn it off for a run before the DNS record is there |

`build.sh` fails, and nothing is published, where Play's fingerprint is neither
given nor `without_play` set: a fingerprint is never made up.

## What is the owner's

Only the owner can do these (the repository, its Pages source and its custom
domain are already set):

1. **The DNS record**: `app.massimo` is a CNAME to `metaworx.github.io` (the
   organization's address, without this repository's name), at the provider of
   `metaworx.ch`.
2. **Enforce HTTPS**: Settings, Pages, "Enforce HTTPS", once GitHub has made the
   certificate for `app.massimo.metaworx.ch` (a while after the DNS record is
   there).
3. **Google Play's app signing certificate**: the SHA-256 fingerprint from the
   Play Console, App signing, "App signing key certificate". Not the upload
   key's. It goes into `packaging/app-host/fingerprints.txt` in Massimo as
   `play <sha256>`, or into this workflow's `play_fingerprint`.
4. **F-Droid's certificate**, if F-Droid signs the app with a key of its own
   (the "Android app" session of Massimo owns the F-Droid recipe: ask it
   through the owner): the line `fdroid <sha256>` in the same file.
5. **Run the workflow**: Actions, "Publish the app's host", Run workflow; or
   `gh workflow run publish.yml --repo metaworx/massimo-app-host`.
   Run it again whenever the pages or `assetlinks.json` change in Massimo's
   `main`.
6. **Check it** with Google's Digital Asset Links statement list tester for
   `https://app.massimo.metaworx.ch`, and on a phone with the app installed,
   `adb shell pm get-app-links ch.metaworx.massimo` (the host should show
   `verified`).

Until step 3, the file names the app key and the rolling key alone. A run
without Play's certificate warns of it in the run's annotations; the
fingerprints of the file are public.

## Tests

```bash
python3 tests/test_checks.py
```

They need Python 3 and nothing else, and run in the `Test` workflow on every
push and pull request, and first in each publishing run. They check the checks:
a folder as the build makes it passes, each way it can be wrong is found, and a
local server stands for the published site, with its redirect, its wrong
content type and its stale bytes.

The pages' own tests (the page's script, the fingerprints against the
certificates, the privacy note) are in Massimo,
`go test ./packaging/app-host`.

## Licence

[GNU Affero General Public License, version 3 or later](LICENSE), the licence
of Massimo.
