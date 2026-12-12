#!/usr/bin/env python3
"""make_release_sources.py - the corresponding source of one letitedit release, in one new folder, ready to attach.

    python -I release/source/make_release_sources.py --version 1.0.0-beta --out <new folder> \
        --editor-repo <editor checkout> --editor-ref <revision used for the installer> \
        --tools-repo <tools checkout> --tools-ref <revision used for the installer> \
        [--mlt-repo <an MLT clone holding 63218a28>]

What it writes (nothing is uploaded, pushed or published):
  letitedit-editor-<version>/       the editor's source (tools/release/make_source_snapshot.py --kind editor) as a git
                                    repo with one commit by letitedit <teamletitedit@gmail.com> and no remote
  letitedit-tools-<version>/        the tool server, skills, Looks and installer scripts the same way (--kind tools)
  letitedit-editor-<version>-src.tar.gz, letitedit-tools-<version>-src.tar.gz
                                    each repo's one commit as an archive (git archive: no other metadata)
  mlt-63218a28-src.tar.gz, mlt-patches/
                                    upstream MLT at 63218a28 (the bundled 7.41.0) and letitedit's eight patches, the
                                    source of app/libmlt-7.dll and the three patched modules
  shotcut-patches/                  the two patches that make Shotcut's source archive the exact source of the bigsh0t
                                    and LADSPA effects
  msys2-sources.tsv, app-binaries-manifest.tsv
                                    the MSYS2 source archives of the bundled MSYS2 DLLs; every program file's origin
  WRITTEN-OFFER.txt, SOURCES.txt (including both original commit hashes), SHA256SUMS.txt
With --platforms mac (the Mac package alone): no Windows files (msys2, binaries manifest, Shotcut patches);
WRITTEN-OFFER.txt is release/source/WRITTEN-OFFER-mac.txt and mac-sources.tsv is release/macos's record at the tools
commit (the tar of those sources is made on the build Mac: release/macos/mac_sources.py tar).
Each snapshot's report (what was kept, what was left out and why) is written beside the folder, not in it.
Exit code 0 when both snapshots are clean or only review items remain (read them in the reports).
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SNAPSHOT = os.path.join(ROOT, "tools", "release", "make_source_snapshot.py")
sys.path.insert(0, os.path.dirname(SNAPSHOT))
import make_source_snapshot as snap  # noqa: E402
sys.path.insert(0, HERE)  # python -I leaves the script directory off sys.path
import make_binary_manifest as binaries  # noqa: E402

MLT_COMMIT = "63218a28d21f1e64b5b9e6671b4ff9146023282c"
MLT_PATCHES = (
    "0001-mlt-qt-fontdirs.patch", "0002-mlt-qtext-weight.patch", "0003-mlt-subtitle-feed-range.patch",
    "0004-mlt-chain-normalizer-ref.patch", "0005-mlt-cache-held-item.patch", "0006-mlt-resample-close.patch",
    "0007-mlt-cache-item-close.patch", "0008-mlt-sdl2-audio-reopen.patch",
)
SHOTCUT_PATCHES = ("bigsh0t-710e7345.patch", "ladspa-swh-0bde1056.patch")
SOURCE_FILES = ("msys2-sources.tsv", "app-binaries-manifest.tsv", "WRITTEN-OFFER.txt")
AUTHOR = {"GIT_AUTHOR_NAME": "letitedit", "GIT_AUTHOR_EMAIL": "teamletitedit@gmail.com",
          "GIT_COMMITTER_NAME": "letitedit", "GIT_COMMITTER_EMAIL": "teamletitedit@gmail.com"}


def run(cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, creationflags=snap.NO_WINDOW, **kw)


def snapshot(kind, repo, ref, version, out, work):
    dest = os.path.join(out, "letitedit-%s-%s" % (kind, version))
    # its output is captured and passed on: run without a console (an agent's shell, say), a snapshot whose git
    # commands write to the inherited handles exited 1 after a clean report (T388)
    got = subprocess.run([sys.executable, "-I", SNAPSHOT, "--repo", repo, "--ref", ref, "--kind", kind,
                          "--version", version, "--out", dest, "--git", "--accept-review"],
                         creationflags=snap.NO_WINDOW, capture_output=True)
    sys.stdout.write(got.stdout.decode("utf-8", "replace"))
    sys.stdout.flush()
    sys.stderr.write("".join(line for line in got.stderr.decode("utf-8", "replace").splitlines(True)
                             if "will be replaced by CRLF" not in line))
    rc = got.returncode
    if rc != 0:
        report = dest + ".report.txt"
        detail = f"Read {report}." if os.path.isfile(report) else "See the error above."
        raise SystemExit(f"The {kind} snapshot was refused (exit {rc}). {detail}")
    for ext in (".report.txt", ".report.json"):   # the reports stay beside the release folder, not in it
        shutil.move(dest + ext, os.path.join(work, os.path.basename(dest) + ext))
    head = snap.resolve_commit(dest, "HEAD")
    who = snap.run(["git", "-C", dest, "log", "-1", "--format=%an <%ae> / %cn <%ce>"], text=True).stdout.strip()
    if who != "letitedit <teamletitedit@gmail.com> / letitedit <teamletitedit@gmail.com>":
        raise SystemExit("the %s snapshot's commit is by %r" % (kind, who))
    archive = dest + "-src.tar.gz"
    run(["git", "-C", dest, "archive", "--format=tar.gz", "--prefix=%s/" % os.path.basename(dest), "-o", archive,
         "HEAD"])
    return head


def holder():
    """The copyright holder, from the installer's one #define (release/HOLDER.md lists every place it appears)."""
    import re
    text = open(os.path.join(ROOT, 'release', 'installer', 'letitedit.iss'), encoding='utf-8-sig').read()
    return re.search(r'^#define Holder "([^"]+)"', text, re.M).group(1)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_linux_sources(repo, commit, recipes=("release/linux/build-engine.sh",), label="Linux"):
    """The Linux recipes and the patch set shipped alongside the snapshots must exist in the binary's tools ref."""
    record = None
    for rel in (*recipes, *("release/source/mlt-patches/" + name for name in MLT_PATCHES)):
        result = subprocess.run(["git", "-C", repo, "cat-file", "blob", commit + ":" + rel],
                                capture_output=True, creationflags=snap.NO_WINDOW)
        if result.returncode or not result.stdout:
            raise SystemExit(f"Missing {label} build source at {commit}: {rel}")
        if rel.endswith(".patch"):
            packed = Path(HERE, "mlt-patches", Path(rel).name).read_bytes()
            if packed.replace(b"\r\n", b"\n") != result.stdout.replace(b"\r\n", b"\n"):
                raise SystemExit(f"{label} source patch differs from the release tooling copy: {rel}")
        if rel == MAC_RECORD:
            record = result.stdout
    return record


# The Mac package (macOS on Apple chips; only with --platforms mac): its recipes, and the record of the engine's and
# libraries' sources (release/macos/mac_sources.py), which goes in the folder as it is at the tools commit.
MAC_RECIPES = ("release/macos/build-deps.sh", "release/macos/build-engine.sh", "release/macos/build-shotcut-edit.py",
               "release/macos/get-qt.sh", "release/macos/mac_sources.py")
MAC_RECORD = "release/macos/mac-sources.tsv"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", required=True, help="a folder that does not exist yet")
    ap.add_argument("--editor-repo", required=True)
    ap.add_argument("--editor-ref", required=True)
    ap.add_argument("--tools-repo", required=True)
    ap.add_argument("--tools-ref", required=True)
    ap.add_argument("--mlt-repo", default=os.path.join(ROOT, "engine-patches", "mlt-build", "mlt"))
    ap.add_argument("--platforms", choices=("windows", "linux", "both", "mac"), default="windows",
                    help="which binaries this source describes (default: windows; mac: the Mac package alone)")
    a = ap.parse_args(argv)
    windows = a.platforms in ("windows", "both")
    linux = a.platforms in ("linux", "both")
    mac = a.platforms == "mac"
    out = os.path.abspath(a.out)
    if os.path.exists(out):
        raise SystemExit("%s exists; choose a new folder" % out)
    # SOURCES.txt below claims these patches for the framework in the Windows installer.
    if windows:
        try:
            binary_manifest = binaries.check_release_manifest(
                Path(HERE, 'app-binaries-manifest.tsv'), Path(a.tools_repo, 'engine-patches/modules/libmlt-7.dll'),
                ('0004', '0005', '0007'))
            binaries.check_installer(binaries.table(Path(HERE, 'app-binaries-manifest.tsv')),
                                     binaries.installer_files(Path(a.tools_repo, 'release', 'installer')))
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from None
    editor_commit = snap.resolve_commit(a.editor_repo, a.editor_ref)
    tools_commit = snap.resolve_commit(a.tools_repo, a.tools_ref)
    if linux:
        check_linux_sources(a.tools_repo, tools_commit)
    mac_record = check_linux_sources(a.tools_repo, tools_commit, MAC_RECIPES + (MAC_RECORD,), "Mac") if mac else None
    snap.check_build_root(a.tools_repo, snap.linked_files())
    mlt_commit = snap.resolve_commit(a.mlt_repo, MLT_COMMIT)
    source_files = ((SOURCE_FILES if windows else ()) + (("WRITTEN-OFFER-linux.txt",) if linux else ())
                    + (("WRITTEN-OFFER-mac.txt",) if mac else ()))
    shotcut_patches = [os.path.join("shotcut-patches", p) for p in (SHOTCUT_PATCHES if windows else ())]
    for name in (*source_files, *(os.path.join("mlt-patches", p) for p in MLT_PATCHES), *shotcut_patches):
        snap.require_file(os.path.join(HERE, name), "Restore the release source inputs in the tooling checkout.")
    snap.require_file(os.path.join(ROOT, "release", "installer", "letitedit.iss"),
                      "Restore the installer definition from the release tooling checkout.")
    work = out + ".reports"
    os.makedirs(out)
    os.makedirs(work, exist_ok=True)
    os.environ.update(AUTHOR)

    editor_head = snapshot("editor", a.editor_repo, editor_commit, a.version, out, work)
    tools_head = snapshot("tools", a.tools_repo, tools_commit, a.version, out, work)

    run(["git", "-C", a.mlt_repo, "archive", "--format=tar.gz", "--prefix=mlt-63218a28/", "-o",
         os.path.join(out, "mlt-63218a28-src.tar.gz"), mlt_commit])
    shutil.copytree(os.path.join(HERE, "mlt-patches"), os.path.join(out, "mlt-patches"))
    for name in shotcut_patches:       # with Unix line ends, as they apply
        path = Path(out, name)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(Path(HERE, name).read_bytes().replace(b"\r\n", b"\n"))
    for name in source_files:
        if name == 'app-binaries-manifest.tsv':
            Path(out, name).write_bytes(binary_manifest)
        else:
            dest = "WRITTEN-OFFER.txt" if not windows else name
            shutil.copyfile(os.path.join(HERE, name), os.path.join(out, dest))
    if mac:
        Path(out, os.path.basename(MAC_RECORD)).write_bytes(mac_record.replace(b"\r\n", b"\n"))

    with open(os.path.join(out, "SOURCES.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("""letitedit {v}: the corresponding source

letitedit is Copyright (C) 2026 {holder}, free software under the GNU GPL version 3 or later. Every bundled part
keeps its own copyright and licence (THIRD-PARTY-NOTICES.md in the tools source, COPYING in the editor source).

Platforms: {platforms}
Original editor commit: {editor_commit}
Original tools commit:  {tools_commit}

letitedit-editor-{v}-src.tar.gz  the editor (a custom build of Shotcut 26.9.27), one tree with no history
                                  (letitedit-editor-{v}/ is the same tree as a git repo with one commit)
letitedit-tools-{v}-src.tar.gz   the tool server, skills, Looks and build scripts
mlt-63218a28-src.tar.gz           MLT at commit {mlt} (the bundled MLT 7.41.0)
WRITTEN-OFFER.txt                 the written offer for corresponding source
""".format(v=a.version, platforms=a.platforms, mlt=mlt_commit, holder=holder(),
           editor_commit=editor_commit, tools_commit=tools_commit))
        if linux:
            f.write("""
Linux x86-64 .run package: release/linux/build-engine.sh builds its MLT engine from the pinned commit above
with all eight patches in mlt-patches/, including 0007 in the Linux framework and 0008 in its SDL2 module. release/linux/build-editor.sh,
stage.sh and package/make-package.sh build the editor and assemble the .run. The engine build records its
dependency revisions in its own SOURCES.txt.
""")
        if mac:
            f.write("""
Mac package (Apple chips, macOS 14 or newer): release/macos/build-engine.sh builds its MLT engine from the pinned
commit above with all eight patches in mlt-patches/; build-deps.sh builds the libraries from pinned, checksummed
release tarballs; get-qt.sh installs the Qt Project's own Qt 6.11.2 for macOS; build-editor.sh and stage.sh build the
editor and assemble letitedit.app, and package/make-payload.sh and package/make-dmg.sh the disk image
(release/macos/README.md).
mac-sources.tsv                   every part's and library's source, with its address and commit or SHA-256
                                  (release/macos/mac_sources.py); the tar of them all,
                                  letitedit-<version>-macos-engine-sources.tar, is attached to the release
""")
        if windows:
            f.write("""
Windows installer:
mlt-patches/                      letitedit's eight MLT patches: 0001-0003 build lib/mlt/libmltqt6.dll and
                                  libmltplus.dll, 0004, 0005 and 0007 libmlt-7.dll, 0006
                                  lib/mlt/libmltresample.dll; 0008 changes no Windows code
                                  (the build scripts: engine-patches/ in the tools source)
shotcut-patches/                  two patches to Shotcut's source archive: bigsh0t-710e7345.patch (the bigsh0t effects)
                                  and ladspa-swh-0bde1056.patch (the LADSPA effects)
msys2-sources.tsv                 the MSYS2 source archives of the MSYS2 DLLs the app bundles (Qt, x264, x265, SoX,
                                  Rubber Band, libmad, ...) and of Eigen, compiled into two others: name, version,
                                  licence, address, size, SHA-256
app-binaries-manifest.tsv         where each program file the installer puts on a PC comes from, and so where its
                                  source is

Every other program file in app/ is from the official Shotcut 26.9.27 Windows build, unchanged, but for
WebView2Loader.dll (Microsoft's) and libCuteLogger.dll (from the editor's source). What Shotcut's build
compiled itself (FFmpeg, frei0r, movit, OpenCV, whisper.cpp ...) has its source in Shotcut's shotcut-src-26.9.27.txz,
with the two patches above; what Shotcut took from MSYS2 has its source in the MSYS2 archives. The manifest says which
is which.
""")

    sums = []
    for base, dirs, files in os.walk(out):
        dirs[:] = [d for d in dirs if not d.startswith("letitedit-") and d != ".git"]
        for name in sorted(files):
            p = os.path.join(base, name)
            if name != "SHA256SUMS.txt":
                sums.append("%s *%s" % (sha256(p), os.path.relpath(p, out).replace(os.sep, "/")))
    with open(os.path.join(out, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(sorted(sums, key=lambda s: s.split("*", 1)[1])) + "\n")

    print("editor %s -> %s\ntools %s -> %s\nwrote %s (reports: %s)" % (
        editor_commit[:10], editor_head[:10], tools_commit[:10], tools_head[:10], out, work))
    return 0


if __name__ == "__main__":
    sys.exit(main())
