#!/usr/bin/env python3
"""make_public_repo.py - the public release repository's next state for one letitedit release, made on this PC.
Nothing is pushed, uploaded or published.

    python -I release/source/make_public_repo.py --sources <make_release_sources.py's folder> \
        --tag v1.0.0-beta-20261124.12 --installer <letitedit-Setup-....exe> --repo letitedit/letitedit \
        --shotcut-source <shotcut-src-26.9.27.txz> [--out <new folder>]

What it writes, in <out> (default: <sources>.public):
  letitedit.git/  a bare git repo: branch main with one commit and the annotated tag <tag>, both by
                  letitedit <teamletitedit@gmail.com> in UTC, unsigned, with no remote. Its tree is the tools snapshot
                  at the top and the editor snapshot in src/ (the two snapshot repos' exact trees), plus
                  .github/workflows/release.yml (release/public-repo/release.yml), .github/release/notes.md (the
                  Release's text, from release/public-repo/notes.md) and .github/release/assets.txt (the Release's
                  files, one name per line). Files of the tools snapshot are replaced with their public form:
                  README.md (from release/public-repo/repo-readme.md, filled in with --repo),
                  LETITEDIT.md (from release/public-repo/letitedit.md) and
                  release/source/WRITTEN-OFFER.txt (this checkout's offer, linking this release's page), and
                  release/source/BUILD.txt says Shotcut's source archive is attached to the release. The
                  README's pictures and badges go in .github/media/ (from release/public-repo/media/).
  staging.tsv     each of the Release's files and where it is on this PC: the installer, MLT's source, Shotcut's own
                  source archive (checked against release/source/upstream/sha256sums-<version>.txt) and the MSYS2
                  source archives that go into one tar. It holds this PC's paths and stays here.
  release.json    the same for release/public-repo/publish.py: the repo's address, the tag, the commit and each
                  Release file with its size, SHA-256 and path here. It stays here too.
--linux-package and --mac-package (a .dmg with its .sha256 and the tar of its engine's sources beside it; read on a Mac,
or on a PC by make-dmg.sh's .dmg.checked record: release/macos/mac_release_asset.py) make a release of that package alone, after --previous-public's Windows.
It refuses (exit 1) when a snapshot repo's or the new repo's git metadata is not clean
(tools/release/make_source_snapshot.py, check_git), when the new files hold a private term, or when a Release file
or required snapshot file is missing or empty. How the repo is pushed and the Release published: release/public-repo/README.md.
"""
import argparse
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TEMPLATES = os.path.join(ROOT, "release", "public-repo")
sys.path.insert(0, os.path.join(ROOT, "tools", "release"))
import make_source_snapshot as snap  # noqa: E402

OFFER_LINK = "https://github.com/letitedit/letitedit/releases"     # the installed offer's link; a release names its own page
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
SHOTCUT_SRC_RE = re.compile(r"^shotcut-src-([0-9]+\.[0-9]+\.[0-9]+)\.txz$")
BUILD_TXT = "release/source/BUILD.txt"


def holder():
    text = open(os.path.join(ROOT, "release", "installer", "letitedit.iss"), encoding="utf-8-sig").read()
    return re.search(r'^#define Holder "([^"]+)"', text, re.M).group(1)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def megabytes(n):
    """The size as Windows shows it (1 MB = 1,048,576 bytes)."""
    return "%d MB" % round(n / 2 ** 20)


def written_offer(path, url):
    """This checkout's written offer (as the installers ship it) with this release's own page as its link."""
    snap.require_file(path, "Restore the file in the release tooling checkout.")
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    if text.count(OFFER_LINK + ".") != 1 or text.count(OFFER_LINK) != 1:
        raise SystemExit("%s: want %r exactly once, found %d" % (path, OFFER_LINK + ".", text.count(OFFER_LINK)))
    if "[" in text or "draft" in text.lower():
        raise SystemExit("%s is a draft or still has a part in brackets to fill in" % path)
    return text.replace(OFFER_LINK, url)


def shotcut_source(path, sums=None):
    """Shotcut's own source archive (shotcut-src-<version>.txz, as Shotcut's GitHub release has it), checked against
    the SHA-256 recorded for it in release/source/upstream/sha256sums-<version>.txt (or `sums`)."""
    path = os.path.abspath(path)
    found = SHOTCUT_SRC_RE.match(os.path.basename(path))
    if not found:
        raise SystemExit("--shotcut-source must be Shotcut's shotcut-src-<version>.txz: %s" % path)
    snap.require_file(path, "Download it from Shotcut's GitHub release (release/source/BUILD.txt).")
    sums = sums or os.path.join(ROOT, "release", "source", "upstream", "sha256sums-%s.txt" % found.group(1))
    snap.require_file(sums, "Restore the file in the release tooling checkout.")
    with open(sums, encoding="utf-8-sig") as f:
        rows = [line.split() for line in f]
    listed = [r[0].lower() for r in rows if len(r) == 2 and r[1].lstrip("*") == os.path.basename(path)]
    if len(listed) != 1:
        raise SystemExit("%s: want one SHA-256 for %s, found %d" % (sums, os.path.basename(path), len(listed)))
    digest = sha256(path)
    if digest != listed[0]:
        raise SystemExit("REFUSED: %s's SHA-256 is %s, not the %s that %s records. Download it again from "
                         "Shotcut's GitHub release." % (path, digest, listed[0], sums))
    return {"name": os.path.basename(path), "bytes": os.path.getsize(path), "sha256": digest, "from": path}


def build_txt(data, name):
    """The snapshot's BUILD.txt (bytes), pointing at the release's own copy of Shotcut's source archive."""
    old = ("source = upstream" + chr(92) + name).encode()     # BUILD.txt writes Windows paths: upstream\<name>
    new = ("source = %s, attached to each letitedit release" % name).encode()
    if new in data:
        return data
    if data.count(old) != 1:
        raise SystemExit("%s: want %r exactly once, found %d" % (BUILD_TXT, old.decode(), data.count(old)))
    return data.replace(old, new)


def repo_metadata(path):
    """release/public-repo/repo.json, checked: what the publish step sets on the repository."""
    snap.require_file(path, "Restore the file in the release tooling checkout.")
    with open(path, encoding="utf-8-sig") as f:
        meta = json.load(f)
    topics = meta.get("topics") or []
    settings = meta.get("settings") or {}
    problems = []
    if not 0 < len(meta.get("description", "")) <= 350 or not meta.get("homepage", "").startswith("https://"):
        problems.append("a description (350 characters at most) and an https homepage")
    if len(topics) > 20 or not all(re.match(r"^[a-z0-9][a-z0-9-]{0,49}$", t) for t in topics):
        problems.append("at most 20 lowercase topics")
    if set(settings) - {"has_issues", "has_discussions", "has_projects", "has_wiki"} or \
            not all(isinstance(v, bool) for v in settings.values()):
        problems.append("settings only has_issues, has_discussions, has_projects, has_wiki, each true or false")
    if meta.get("fork_pr_approval") not in (None, "first_time_contributors_new_to_github", "first_time_contributors",
                                            "all_external_contributors"):
        problems.append("fork_pr_approval as GitHub names it")
    invite = meta.get("discord_invite") or ""
    if invite and not re.match(r"^https://discord\.(gg|com/invite)/[A-Za-z0-9-]+$", invite):
        problems.append("discord_invite empty or a https://discord.gg/<code> invite")
    if problems:
        raise SystemExit("%s: want %s" % (path, "; ".join(problems)))
    return meta


def git(gitdir, *args, env=None, data=None):
    return snap.run(["git", "--git-dir", gitdir, *args], env=env,
                    input=data).stdout.decode("utf-8", "replace").strip()


def one(pattern, what):
    found = [p for p in glob.glob(pattern) if os.path.isdir(p)]
    if len(found) != 1:
        raise SystemExit("want one %s (%s), found %d" % (what, pattern, len(found)))
    return found[0]


def msys2_archives(sources, archive_dir):
    """The MSYS2 source archives msys2-sources.tsv names, deduplicated (several packages share one source), each
    checked against its listed SHA-256."""
    out, seen = [], set()
    manifest = os.path.join(sources, "msys2-sources.tsv")
    fix = "Regenerate the source bundle with make_release_sources.py."
    snap.require_file(manifest, fix)
    with open(manifest, encoding="utf-8-sig") as f:
        head = f.readline().rstrip("\n").split("\t")
        if not {"source_url", "sha256"}.issubset(head):
            raise SystemExit(f"Missing source_url or sha256 columns in {manifest}. {fix}")
        for number, line in enumerate(f, 2):
            row = dict(zip(head, line.rstrip("\n").split("\t")))
            if not row.get("source_url") or not row.get("sha256"):
                raise SystemExit(f"Missing source_url or sha256 in {manifest}, line {number}. {fix}")
            name = row["source_url"].rsplit("/", 1)[-1]
            key = (name, row["sha256"])
            if key in seen:
                continue
            seen.add(key)
            path = os.path.join(archive_dir, name)
            snap.require_file(path, "Restore the listed source archive or point --msys2-dir at its folder.")
            if sha256(path) != row["sha256"]:
                raise SystemExit(f"MSYS2 source archive differs from {manifest}: {path}. Restore the listed archive.")
            out.append(path)
    if not out:
        raise SystemExit(f"No source archives listed in {manifest}. {fix}")
    return out


def readme_downloads(downloads, repo):
    """The Windows download always describes its own release, even in a Linux-only snapshot."""
    win = downloads["windows"]
    linux = downloads.get("linux")
    install = ""
    status = "Unavailable in this tag"
    if linux:
        url = "https://github.com/%s/releases/download/%s/%s" % (repo, linux["tag"], linux["name"])
        install = Path(TEMPLATES, "install-linux.md").read_text(encoding="utf-8-sig").format(
            url=url, installer=linux["name"], tag=linux["tag"]).strip() + "\n\n"
        status = "Available in [%s](%s)" % (linux["tag"], url)
    # the Mac package: its install section and its status row exist only once a Mac download does
    mac = downloads.get("mac")
    mac_install = mac_row = ""
    if mac:
        url = "https://github.com/%s/releases/download/%s/%s" % (repo, mac["tag"], mac["name"])
        mac_install = Path(TEMPLATES, "install-mac.md").read_text(encoding="utf-8-sig").format(
            url=url, installer=mac["name"], tag=mac["tag"]).strip() + "\n\n"
        mac_row = "\n| Mac package (Apple chips, macOS 14 or newer) | Available in [%s](%s) | Antigravity, an Apple-signed app |" % (mac["tag"], url)
    return dict(tag=win["tag"], version=win["tag"][1:], installer=win["name"], installer_size=megabytes(win["bytes"]),
                linux_install=install, linux_status=status, mac_install=mac_install, mac_status_row=mac_row)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sources", required=True, help="the folder make_release_sources.py wrote")
    ap.add_argument("--tag", required=True, help="the release's tag, v<version>")
    packages = ap.add_mutually_exclusive_group(required=True)
    packages.add_argument("--installer", help="the Windows .exe this release ships")
    packages.add_argument("--linux-package", help="the Linux .run, beside its .run.sha256 and LINUX-SOURCES.txt")
    packages.add_argument("--mac-package", help="the Mac .dmg (Apple chips), beside its .dmg.sha256 and "
                                                "letitedit-<version>-macos-engine-sources.tar")
    ap.add_argument("--previous-public", help="previous prepared public folder, used as the release commit parent")
    ap.add_argument("--rehearse", action="store_true", help="prepare a dry-run-only record without creating a tag")
    ap.add_argument("--repo", required=True, help="the release repository's address on GitHub, <owner>/<name>")
    ap.add_argument("--shotcut-source", required=True,
                    help="Shotcut's own source archive, shotcut-src-<version>.txz, from Shotcut's GitHub release")
    ap.add_argument("--shotcut-sums", help="the SHA-256 list it is checked against "
                                           "(default: release/source/upstream/sha256sums-<version>.txt)")
    ap.add_argument("--msys2-dir", help="where the MSYS2 source archives are (default: beside --sources)")
    ap.add_argument("--out", help="a folder that does not exist yet (default: <sources>.public)")
    ap.add_argument("--private-terms", default=snap.DEFAULT_TERMS)
    a = ap.parse_args(argv)
    sources = os.path.abspath(a.sources)
    out = os.path.abspath(a.out or sources.rstrip(os.sep) + ".public")
    if not a.tag.startswith("v") or not all(c.isalnum() or c in ".+-" for c in a.tag[1:]):
        raise SystemExit("the tag must be v<version>, letters, digits and . + - only: %r" % a.tag)
    if not REPO_RE.match(a.repo):
        raise SystemExit("the repo must be <owner>/<name> as GitHub spells it: %r" % a.repo)
    if os.path.exists(out):
        raise SystemExit("%s exists; choose a new folder" % out)
    version = a.tag[1:]
    block, review = snap.load_terms(a.private_terms)
    if not block:
        raise SystemExit("no blocking private terms loaded from %s; nothing is checked without them" % a.private_terms)
    terms = block + review        # the private terms name the account too

    tools = one(os.path.join(sources, "letitedit-tools-*"), "tools snapshot repo")
    editor = one(os.path.join(sources, "letitedit-editor-*"), "editor snapshot repo")
    commits = {}
    for kind, repo in (("tools", tools), ("editor", editor)):
        commits[kind] = snap.resolve_commit(repo, "HEAD")
        problems = snap.check_git(repo, terms)
        if problems:
            raise SystemExit("REFUSED: %s's git metadata:\n  %s" % (repo, "\n  ".join(problems)))
        snap.check_committed_snapshot(repo, kind, commits[kind])

    linux = bool(a.linux_package)
    mac = bool(a.mac_package)
    source_note = Path(sources, "SOURCES.txt")
    platforms = re.findall(r"^Platforms: (.*)$", source_note.read_text(encoding="utf-8-sig"), re.M) if source_note.exists() else []
    if linux and platforms not in (["linux"], ["both"]):
        raise SystemExit("A Linux package needs a source bundle made with --platforms linux or both")
    if mac and platforms != ["mac"]:
        raise SystemExit("A Mac package needs a source bundle made with --platforms mac")
    if not linux and not mac and platforms and platforms not in (["windows"], ["both"]):
        raise SystemExit("A Windows installer needs a Windows source bundle")
    installer = os.path.abspath(a.linux_package or a.mac_package or a.installer)
    if not linux and not mac and not installer.lower().endswith(".exe"):
        raise SystemExit("--installer is for a Windows .exe; use --linux-package for a .run")
    snap.require_file(installer, "Point --installer at the completed release installer.")
    mlt_pattern = os.path.join(sources, "mlt-*-src.tar.gz")
    mlt = glob.glob(mlt_pattern)
    if len(mlt) != 1:
        raise SystemExit(f"Expected one MLT source archive at {mlt_pattern}, found {len(mlt)}. "
                         "Regenerate the source bundle with make_release_sources.py.")
    snap.require_file(mlt[0], "Regenerate the source bundle with make_release_sources.py.")
    msys2 = [] if linux or mac else msys2_archives(sources, a.msys2_dir or os.path.dirname(sources))
    msys2_tar = "letitedit-%s-msys2-sources.tar" % version
    shotcut = shotcut_source(a.shotcut_source, a.shotcut_sums)
    installer_bytes, installer_sha = os.path.getsize(installer), sha256(installer)
    package = {"name": os.path.basename(installer), "bytes": installer_bytes, "sha256": installer_sha, "from": installer}
    files = [package]
    if linux:
        from linux_release_asset import check_engine_sources, check_package, check_ubuntu_sources
        inventory = Path(installer).with_name("LINUX-SOURCES.txt")
        snap.require_file(inventory, "Run release/linux/source_inventory.py in the Linux build image.")
        listed = "release/linux/engine-sources.tsv"
        got = subprocess.run(["git", "-C", tools, "cat-file", "blob", "%s:%s" % (commits["tools"], listed)],
                             capture_output=True, creationflags=snap.NO_WINDOW)
        if not got.returncode and got.stdout != Path(ROOT, listed).read_bytes().replace(b"\r\n", b"\n"):
            raise SystemExit("REFUSED: the tools snapshot and this checkout have another %s. Make the source bundle again." % listed)
        files.append(check_package(installer, installer_sha, a.private_terms, inventory=inventory))
        files.append({"name": inventory.name, "bytes": inventory.stat().st_size, "sha256": sha256(inventory),
                      "from": str(inventory)})
        ubuntu = check_ubuntu_sources(inventory)
        files.append({"name": ubuntu.name, "bytes": ubuntu.stat().st_size, "sha256": sha256(ubuntu),
                      "from": str(ubuntu)})
        engine = check_engine_sources(inventory, a.private_terms)
        if engine:
            files.append({"name": engine.name, "bytes": engine.stat().st_size, "sha256": sha256(engine),
                          "from": str(engine)})
    if mac:
        # the image, its .sha256 and the tar of the engine's and libraries' sources, against the record the tools
        # snapshot, this checkout and the source bundle hold
        import importlib.util
        spec = importlib.util.spec_from_file_location("mac_release_asset",
                                                      os.path.join(ROOT, "release", "macos", "mac_release_asset.py"))
        mac_asset = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mac_asset)
        if mac_asset.version_of(os.path.basename(installer)) != version:
            raise SystemExit("The .dmg's version is not the tag's: %s" % os.path.basename(installer))
        listed = "release/macos/mac-sources.tsv"
        got = subprocess.run(["git", "-C", tools, "cat-file", "blob", "%s:%s" % (commits["tools"], listed)],
                             capture_output=True, creationflags=snap.NO_WINDOW)
        record = got.stdout.replace(b"\r\n", b"\n")
        if got.returncode or not record or record != Path(ROOT, listed).read_bytes().replace(b"\r\n", b"\n") \
                or record != Path(sources, "mac-sources.tsv").read_bytes():
            raise SystemExit("REFUSED: the tools snapshot, the source bundle and this checkout have another %s. "
                             "Make the source bundle again." % listed)
        files.append(mac_asset.check_package(installer, installer_sha, a.private_terms))
        engine = Path(installer).with_name(mac_asset.sources_name(version))
        snap.require_file(str(engine), "Make it with release/macos/mac_sources.py tar on the build Mac.")
        mac_asset.check_engine_sources(engine, record, a.private_terms)
        files.append({"name": engine.name, "bytes": engine.stat().st_size, "sha256": sha256(engine),
                      "from": str(engine)})
    files.extend([{"name": os.path.basename(mlt[0]), "bytes": os.path.getsize(mlt[0]), "sha256": sha256(mlt[0]),
                   "from": mlt[0]}, shotcut])
    assets = sorted([f["name"] for f in files] + ([msys2_tar] if msys2 else []))

    previous_commit = None
    downloads = {}
    if a.previous_public:
        previous = json.loads(Path(a.previous_public, "release.json").read_text(encoding="utf-8-sig"))
        previous_dir = str(Path(a.previous_public, "letitedit.git").resolve())
        previous_commit = git(previous_dir, "rev-parse", "refs/heads/main")
        if (previous["repo"], previous["commit"]) != (a.repo, previous_commit) or a.tag == previous["tag"]:
            raise SystemExit("Choose the preceding release of the same repository and a new tag")
        downloads.update(previous.get("downloads", {}))
        if not downloads:  # the original Windows release record predates platform fields
            win, = [f for f in previous["assets"] if f["name"].endswith(".exe")]
            downloads["windows"] = {"name": win["name"], "bytes": win["bytes"], "tag": previous["tag"]}
    if (linux or mac) and "windows" not in downloads:
        raise SystemExit("Use --previous-public for the existing Windows download and public main")
    downloads["linux" if linux else "mac" if mac else "windows"] = {"name": package["name"], "bytes": installer_bytes,
                                                                    "tag": a.tag}

    notes_path = os.path.join(TEMPLATES, "notes-linux.md" if linux else "notes-mac.md" if mac else "notes.md")
    readme_path = os.path.join(TEMPLATES, "repo-readme.md")
    overview_path = os.path.join(TEMPLATES, "letitedit.md")
    workflow_path = os.path.join(TEMPLATES, "release.yml")
    for path in (notes_path, readme_path, overview_path, workflow_path,
                 os.path.join(ROOT, "release", "installer", "letitedit.iss")):
        snap.require_file(path, "Restore the file in the release tooling checkout.")
    meta = repo_metadata(os.path.join(TEMPLATES, "repo.json"))
    if "linux" in downloads and "linux" not in meta["topics"]:
        meta["topics"].append("linux")
    if "mac" in downloads and "macos" not in meta["topics"]:
        meta["topics"].append("macos")
    discord = ("\n\nChat with other creators on [Discord](%s)." % meta["discord_invite"]
               if meta.get("discord_invite") else "")   # no invite yet: no Discord line, never a dead link
    fields = dict(version=version, tag=a.tag, repo=a.repo, installer=os.path.basename(installer), msys2=msys2_tar,
                  mlt=os.path.basename(mlt[0]), holder=holder(), installer_size=megabytes(installer_bytes),
                  installer_sha256=installer_sha, discord=discord, shotcut_src=shotcut["name"],
                  shotcut_src_size=megabytes(shotcut["bytes"]), shotcut_src_sha256=shotcut["sha256"],
                  ubuntu_sources=ubuntu.name if linux else "",
                  engine_sources=engine.name if (linux or mac) and engine else "",
                  dmg=package["name"], dmg_size=megabytes(installer_bytes), dmg_sha256=installer_sha)
    forms_dir = os.path.join(TEMPLATES, "issue-templates")
    issue_forms = {}
    for fname in sorted(os.listdir(forms_dir)):
        with open(os.path.join(forms_dir, fname), encoding="utf-8-sig") as f:
            issue_forms[fname] = f.read().replace("{repo}", a.repo)
    contributing_path = os.path.join(TEMPLATES, "contributing.md")
    snap.require_file(contributing_path, "Restore the file in the release tooling checkout.")
    with open(contributing_path, encoding="utf-8-sig") as f:
        contributing = f.read()
    with open(notes_path, encoding="utf-8-sig") as f:
        notes = f.read().format(**fields)
    with open(readme_path, encoding="utf-8-sig") as f:
        readme = f.read().format(**dict(fields, **readme_downloads(downloads, a.repo)))
    with open(overview_path, encoding="utf-8-sig") as f:
        overview = f.read().format(tag=downloads["windows"]["tag"])
    with open(workflow_path, encoding="utf-8-sig") as f:
        workflow = f.read()
    offer_name = "WRITTEN-OFFER-linux.txt" if linux else "WRITTEN-OFFER-mac.txt" if mac else "WRITTEN-OFFER.txt"
    offer = written_offer(os.path.join(ROOT, "release", "source", offer_name),
                          "https://github.com/%s/releases/tag/%s" % (a.repo, a.tag))
    public = {"README.md": readme, "LETITEDIT.md": overview,
              "release/source/WRITTEN-OFFER.txt": offer}                    # in place of the snapshot's own
    added = {"CONTRIBUTING.md": contributing}                                   # new at the top
    extra = {
        ".github/workflows/release.yml": workflow,
        ".github/release/notes.md": notes,
        ".github/release/assets.txt": "# The Release's files: the draft release staging-<tag> must hold exactly these.\n"
                                      + "".join(n + "\n" for n in assets),
        **public,
        **added,
    }
    extra["repo.json (the repository's description, topics and settings)"] = json.dumps(meta)
    for fname, text in issue_forms.items():
        extra[".github/ISSUE_TEMPLATE/" + fname] = text
    media_dir = os.path.join(TEMPLATES, "media")
    media = {}
    for fname in sorted(os.listdir(media_dir)) if os.path.isdir(media_dir) else []:
        if not re.match(r"^[a-z0-9][a-z0-9.-]*\.(png|jpg|svg)$", fname):
            raise SystemExit("unexpected file in %s: %s" % (media_dir, fname))
        with open(os.path.join(media_dir, fname), "rb") as f:
            media[fname] = f.read()
        extra[".github/media/" + fname] = media[fname].decode("latin-1")   # the term check reads its bytes too
    for path, text in extra.items():
        hits = [t for t in terms if t.lower() in text.lower()]
        if hits:
            raise SystemExit("REFUSED: %s holds a private term (%s)" % (path, ", ".join(hits)))

    os.makedirs(out)
    gitdir = os.path.join(out, "letitedit.git")
    snap.run(["git", "init", "-q", "--bare", "-b", "main", gitdir])
    git(gitdir, "fetch", "-q", "--no-tags", tools, f"{commits['tools']}:refs/snapshot/tools")
    git(gitdir, "fetch", "-q", "--no-tags", editor, f"{commits['editor']}:refs/snapshot/editor")
    if previous_commit:
        git(gitdir, "fetch", "-q", "--no-tags", previous_dir, "refs/heads/main")
    os.remove(os.path.join(gitdir, "FETCH_HEAD"))   # it names this PC's folders
    epoch = max(int(git(gitdir, "show", "-s", "--format=%ct", r)) for r in ("refs/snapshot/tools",
                                                                          "refs/snapshot/editor"))
    title = git(gitdir, "show", "-s", "--format=%s", "refs/snapshot/tools")
    env = snap.git_env(epoch)

    def mktree(entries):
        """A tree object from (mode, type, id, name) entries; git puts them in its order."""
        data = b"".join(("%s %s %s\t%s" % e).encode("utf-8") + b"\0" for e in entries)
        return git(gitdir, "mktree", "-z", data=data)

    def blob(text):
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        return git(gitdir, "hash-object", "-w", "--no-filters", "--stdin", data=data)

    def entries(tree):
        return [tuple(line.split(" ", 2)[:2]) + tuple(line.split(" ", 2)[2].split("\t", 1))
                for line in git(gitdir, "ls-tree", "-z", tree).split("\0") if line]

    def replace(tree, parts, blob_id):
        """tree with its existing file at parts (a path split on /) holding blob_id instead."""
        old = entries(tree)
        hit = [e for e in old if e[3] == parts[0]]
        if len(hit) != 1 or (len(parts) == 1) != (hit[0][1] == "blob"):
            raise SystemExit("the tools snapshot has no file %s to replace" % "/".join(parts))
        mode, kind, oid, name = hit[0]
        new = blob_id if len(parts) == 1 else replace(oid, parts[1:], blob_id)
        return mktree([e if e[3] != name else (mode, kind, new, name) for e in old])

    # the tools snapshot's tree with its public README and written offer, the editor snapshot's tree as src/ and the
    # release files in .github/
    tools_tree = git(gitdir, "rev-parse", "refs/snapshot/tools^{tree}")
    got = subprocess.run(["git", "--git-dir", gitdir, "cat-file", "blob", "refs/snapshot/tools:" + BUILD_TXT],
                         capture_output=True)
    try:
        if got.returncode or not got.stdout:
            raise SystemExit("the tools snapshot has no %s. Regenerate the source bundle with make_release_sources.py."
                             % BUILD_TXT)
        public[BUILD_TXT] = (Path(TEMPLATES, "BUILD-linux.txt").read_bytes() if linux
                             else Path(TEMPLATES, "BUILD-mac.txt").read_bytes() if mac
                             else build_txt(got.stdout, shotcut["name"]))
        hits = [t for t in terms if t.lower() in public[BUILD_TXT].decode("latin-1").lower()]
        if hits:
            raise SystemExit("REFUSED: %s holds a private term (%s)" % (BUILD_TXT, ", ".join(hits)))
    except SystemExit:
        shutil.rmtree(out, ignore_errors=True)
        raise
    for path, text in public.items():
        tools_tree = replace(tools_tree, path.split("/"), blob(text))
    top = entries(tools_tree)
    if {e[3] for e in top} & ({"src", ".github"} | set(added)):
        raise SystemExit("the tools snapshot has its own src/, .github/ or %s: they would collide" % ", ".join(added))
    top += [("100644", "blob", blob(text), name) for name, text in added.items()]
    workflows = mktree([("100644", "blob", blob(extra[".github/workflows/release.yml"]), "release.yml")])
    release = mktree([("100644", "blob", blob(extra[".github/release/notes.md"]), "notes.md"),
                      ("100644", "blob", blob(extra[".github/release/assets.txt"]), "assets.txt")])
    github_entries = [("040000", "tree", workflows, "workflows"), ("040000", "tree", release, "release"),
                      ("040000", "tree", mktree([("100644", "blob", blob(text), fname)
                                                 for fname, text in issue_forms.items()]), "ISSUE_TEMPLATE")]
    if media:
        github_entries.append(("040000", "tree", mktree([("100644", "blob", blob(data), fname)
                                                         for fname, data in media.items()]), "media"))
    github = mktree(github_entries)
    tree = mktree(top + [("040000", "tree", git(gitdir, "rev-parse", "refs/snapshot/editor^{tree}"), "src"),
                         ("040000", "tree", github, ".github")])
    commit = git(gitdir, "commit-tree", tree, *(["-p", previous_commit] if previous_commit else []), "-m", title, env=env)
    git(gitdir, "update-ref", "refs/heads/main", commit, env=env)
    if not a.rehearse:
        git(gitdir, "tag", "-a", a.tag, "-m", "letitedit %s" % version, commit, env=env)
    for ref in ("refs/snapshot/tools", "refs/snapshot/editor"):
        git(gitdir, "update-ref", "-d", ref)
    git(gitdir, "reflog", "expire", "--expire=now", "--all")
    git(gitdir, "gc", "-q", "--prune=now")

    problems = snap.check_git(gitdir, terms)
    if problems:
        shutil.move(out, out + ".refused")
        raise SystemExit("REFUSED: the new repo's git metadata:\n  %s" % "\n  ".join(problems))

    with open(os.path.join(out, "staging.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("asset\tbytes\tsha256\tfrom\n")
        for row in files:
            f.write("%s\t%d\t%s\t%s\n" % (row["name"], row["bytes"], row["sha256"], row["from"]))
        if msys2:
            f.write("%s\t\t\ta tar of these %d archives, each under its own name: %s\n" % (
                msys2_tar, len(msys2), ";".join(msys2)))
    record = {"format": "letitedit-public-release/1", "repo": a.repo, "tag": a.tag, "version": version,
              "commit": commit, "tree": tree, "metadata": meta, "assets": files,
              "downloads": downloads, "previous_commit": previous_commit, "rehearsal": a.rehearse,
              "msys2_tar": {"name": msys2_tar, "archives": msys2} if msys2 else None}
    with open(os.path.join(out, "release.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(record, f, indent=1)
        f.write("\n")
    print("version %s -> commit %s (tree %s)\nrepo %s (for github.com/%s)\nRelease files: %s\nnothing pushed" % (
        a.tag, commit[:10], tree[:10], gitdir, a.repo, ", ".join(assets)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
