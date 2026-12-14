# The public release repository

letitedit's releases go on a public repository of their own, under letitedit's GitHub organization
(`letitedit/letitedit`): each release is one commit of its source (the tools at the top, the editor in `src/`), a tag,
and a GitHub Release with the installer. The development repositories are separate and stay private.

| File here | In the release repository |
|---|---|
| `release.yml` | `.github/workflows/release.yml`: publishes the Release for a pushed tag (below) |
| `notes.md` | `.github/release/notes.md`, filled in: the Release's text |
| `repo-readme.md` | `README.md`, filled in, in place of the tools' own (the repository's front page) |
| `letitedit.md` | `LETITEDIT.md`, in place of the internal development guide |
| `media/` | `.github/media/`: the README's screenshots and badges (no outside image service) |
| `contributing.md` | `CONTRIBUTING.md` |
| `issue-templates/` | `.github/ISSUE_TEMPLATE/`: the bug and idea forms, and `config.yml` |
| `repo.json` | Not a file there: the description, homepage, topics and settings `publish.py` applies, and the Discord invite (the README's Discord line; empty: no Discord line anywhere) |

`release/source/make_public_repo.py --repo letitedit/letitedit` makes the repository's next state on the build PC (a
bare git repo with the new commit and tag, by `letitedit <teamletitedit@gmail.com>` in UTC), with the written offer's
link set to this release, plus `staging.tsv` and `release.json`, the Release's files and where they are here. It takes
`--shotcut-source <shotcut-src-<version>.txz>`, Shotcut's own source archive from Shotcut's GitHub release (kept in
the git-ignored `release/source/upstream/shotcut-<version>/`), and refuses it unless its SHA-256 is the one
`release/source/upstream/sha256sums-<version>.txt` records; it is one of the Release's files.

**Before every release: the public pages say what that tag ships.** Update `repo-readme.md`'s "Release status"
table and its "Automate it" lines, and `letitedit.md`'s "later work" lines, to what the release really holds, for
example Linux and windowless Codex editing once they ship. Then run `tests/t414/check_render.py`'s checks
(placeholders, the `#whats-bundled` anchor, the leak list).

**Before the next Windows release, put the engine framework built with patch 0007 in place.** The release sources list `mlt-patches/0007-mlt-cache-item-close.patch` for `libmlt-7.dll` (`release/source/make-fork-source.sh`, `make_release_sources.py`); the `app/libmlt-7.dll` shipped up to 20261126.6 was built without it. It was rebuilt on 3 Dec 2026 (SHA-256 `7322e551...`, with 0004, 0005 and 0007; `tests/t471/REPORT.md`) with `engine-patches/mlt-cache-held-item/build_libmlt.sh`, passed `engine-patches/check_engine.py`, and is recorded in `engine-patches/modules/SHA256SUMS.txt` and `release/source/framework-patches.json`; a later rebuild has another SHA-256 and needs the same. Use that DLL in both `app/` and `engine-patches/modules/` (the installer takes it from the latter; `engine-patches/deploy.ps1` copies it to `app/`). Then run `python release/source/make_binary_manifest.py --installer release/installer --out release/source/app-binaries-manifest.tsv --require-patch 0007` on the checkout the installer is built from, after staging, and commit the list. Source-bundle preparation checks the installer DLL against its patch record and manifest row, and the whole list against what the installer ships, before creating output. A file it doesn't know is `unknown` and stops it: record its origin in `known-binaries.tsv`, and for a new MSYS2 package run `msys2_sources.py fetch`.

## A Linux-only release following Windows

Use the editor and tools commits from the Linux package build. The source step defaults to Windows.
Select Linux explicitly, then give the repository builder the finished package with its original
`.run.sha256`, `LINUX-SOURCES.txt`, `letitedit-<version>-linux-ubuntu-sources.tar` and (unless `release/linux/engine-sources.tsv` says `Attached: no`) `letitedit-<version>-linux-engine-sources.tar` beside it. Generate the inventory in the Linux build image as described in
`release/linux/README.md`. Supply the preceding prepared public folder for its Windows download information
and public commit. A tagless rehearsal uses these commands:

    python -I release/source/make_release_sources.py --platforms linux --version <version> --out <sources> --editor-repo <editor> --editor-ref <editor-commit> --tools-repo <populated-tools-checkout> --tools-ref <tools-commit> --mlt-repo <MLT-checkout>
    python -I release/source/make_public_repo.py --sources <sources> --linux-package <package.run> --tag <v-version> --repo letitedit/letitedit --previous-public <previous.public> --shotcut-source <shotcut-src-26.9.27.txz> --out <rehearsal.public> --rehearse
    python -I release/public-repo/publish.py --public <rehearsal.public>

The builder checks the packaged file list and contents using the public installer privacy rules, verifies the
package digest, embedded system/version and the inventory's list of shared libraries. It stages the .run,
its .sha256, `LINUX-SOURCES.txt`, the tars of Ubuntu's source packages and of the engine's sources (`release/linux/README.md`), MLT source and upstream Shotcut source. The workflow requires the inventory and those tars,
checks the .sha256 again, includes every asset in SHA256SUMS.txt and passes `--latest=false`
for Linux. The README keeps the previous Windows tag and installer. Linux-only releases omit MSYS2 archives.

The rehearsal has no tag or remote and cannot be published. After the owner's publish approval, prepare a fresh
folder from the final inputs without `--rehearse` and dry-run it again. For an existing public repository, the
publisher checks the preceding main, stages the files, pushes the new tag, verifies the Release and only then
fast-forwards main to the new download page. A changed public main stops the run. Old release tags remain available.

## Publishing a release: `publish.py`

    python -I release/public-repo/publish.py --public <make_public_repo.py's folder>          # dry run, the default
    python -I release/public-repo/publish.py --public <folder> --app-id <App ID> --key <app.pem> --go [--release-check <gate/release-check.json>] [--keep-private]

Windows releases require `--release-check` for `--go`. Use the passing receipt written by `tools/lead/release_check.py`
beside the unchanged promotion `summary.json`. Keep both private. A changed installer needs a new check. The upload
must also have the expected SHA-256 before the tag is pushed.

Everything is done as the organization's GitHub App (`letitedit-release`, owned by the organization; its pushes and
API calls show as `letitedit-release[bot]`), with installation tokens made from the App's private key. A person's
GitHub account is never used for the release repository, because GitHub shows who pushed, who created a repository,
who ran a workflow and who made a repository public. The key is kept outside every repository or in a git-ignored
file, and is passed by path; nothing about it is committed.

In order: it reads the App (it must belong to the organization) and its installation; creates the repository,
private, with the description, homepage, topics, Issues and Discussions from `repo.json`; pushes `main` (no tag yet,
so nothing runs); uploads the Release's files (`staging.tsv`; the MSYS2 archives as one tar) to a **draft** release
named `staging-<tag>` (drafts are not public); pushes the tag, which starts `release.yml` on GitHub's own runner; waits
for the Release and checks its files' SHA-256s against this PC's; makes the repository public; asks approval for
first-time contributors' pull-request workflow runs; and checks without signing in that the repository is public and
the organization shows no people. A run that stops can be run again. `--keep-private` stops before going public,
after checking without signing in that the repository can't be read and the organization shows no people; a second
run without it finishes. Tokens are re-made before each upload and the tag push once the last is near its hour.

**Followers and public members.** A follow of the organization is public and ties that account to it. Before going
public the script reads, signed out, the organization's public members and followers; if one of them is a private
account (its login is one of the private terms), it refuses unless `--owner-may-follow` says the owner chose to
(the owner's account has followed `letitedit` since 27 Nov by his choice, so releases pass `--owner-may-follow`).
It never prints those logins.

**A private rehearsal** (`--go --keep-private`) behaves as the real run up to step 7: on a private repository the
workflow runs on GitHub's runners from the organization's included private-repository minutes (2,000 a month on
GitHub Free; one run takes a few), its `permissions: contents: write` applies as it does in
public, and the Release is marked pre-release for a beta tag. The Release and its files are visible only to the
organization's members until the repository goes public.

**git never reaches anyone's sign-in.** This PC's own git settings send github.com sign-ins to a person's account
(Git Credential Manager, and the GitHub CLI for github.com). `publish.py` runs git with no system or global config
(`GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL` empty), the helper list emptied anyway, prompts off, and the App's token
as an HTTP header through the environment, never on a command line; it refuses to start if git still sees any outside
setting.

**The App's permissions** (repository permissions; GitHub's "Permissions required for GitHub Apps"): Contents read
and write (push, releases, their files), Workflows read and write (the push carries `.github/workflows/`),
Administration read and write (create the repository, topics, Discussions, make it public, the approval setting).
Metadata read comes with every App. No webhook. After the repository is public and published, Administration can be
dropped and the installation narrowed to this one repository; a later release then needs only Contents and Workflows,
unless it makes another repository.

## The workflow

`release.yml` runs only on GitHub's runners: a self-hosted runner is never attached to a public repository. It uses no
actions and no secret but its own `GITHUB_TOKEN`, and only a tag push starts it (no pull request, no manual run), so
the Release reads "github-actions released this". It checks the draft's files against `.github/release/assets.txt`,
publishes the Release with `SHA256SUMS.txt` (marked pre-release for a beta tag), and deletes the draft.

## The website

The site's Download button points at the Release's installer by its tag (`/releases/download/<tag>/<file>`);
`/releases/latest/` would skip a pre-release. The site goes live with its own deploy, after the Release is public.

For each published Linux beta, update the site repository's `release/linux.json` with the verified
package build, version, tag, asset filename, size and SHA-256. Check the generated `/latest.json`
before the site deploy. Its top-level release fields describe Windows. The separate `linux` object
carries the Linux package's `build` (YYYYMMDD.N), `version` and `url` (`https://letitedit.app/#get`).
An optional `notes` string in that object tells Linux users what changed in one line. A Linux-only
release updates that object and preserves the current Windows release fields.

A `mac` object does the same for the Mac app: `build` (YYYYMMDD.N, the app's own, as in its payload's
`letitedit-install.json`), `version` (when present it names that same build, `1.0.0-beta-YYYYMMDD.N`), `url` (the disk image's https address, on `letitedit.app` or under
`https://github.com/letitedit/letitedit/releases/`) and an optional one-line `notes`. The editor says "letitedit <version> is ready for Mac"; its Download button opens `url`.
