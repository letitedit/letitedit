#!/usr/bin/env python3
"""publish.py - publish one letitedit release to its public GitHub repository, as the organization's GitHub App.

    python -I release/public-repo/publish.py --public <make_public_repo.py's folder>                  (a dry run)
    python -I release/public-repo/publish.py --public <folder> --app-id <App ID or Client ID> --key <app.pem> --go
        [--release-check <gate/release-check.json> for Windows] [--keep-private]

A dry run is the default. It checks everything on this PC (the repo's git metadata, every Release file's size and
SHA-256, that git here cannot reach anyone's sign-in) and prints every request and push the real run would make, in
order. It sends nothing and needs no key.

With --go it does release/public-repo/README.md's steps, each with the App's own token and nothing else:
  1. reads the App (GET /app, with a token signed by its key): it must belong to the organization, not a person;
  2. creates the repository, private, under the organization (or reuses the private one an earlier run made), with
     the description, homepage, topics, Issues and Discussions from release/public-repo/repo.json (kept in
     release.json);
  3. pushes main (no tag yet, so nothing runs);
  4. uploads the Release's files to the draft release staging-<tag> (drafts are not public);
  5. pushes the tag: the repository's workflow (.github/workflows/release.yml) publishes the Release on GitHub's own
     runner as github-actions[bot] and deletes the draft;
  6. waits for the Release and checks its files against this PC's SHA-256s;
  7. makes the repository public (with --keep-private: checks without signing in that it can't be read, and stops;
     run again without it to finish), sets which
     contributors' pull-request workflow runs wait for approval, then checks without signing in that the repository
     can be read by anyone and the organization shows no people.
A run that stops part way can be run again: each step looks first at what is already there.

git runs with this PC's own git settings ignored (no system or global config, so no credential helper and nobody's
sign-in), prompts off, and the token sent as a header through the environment, never on a command line. API calls
never send the token to another host on a redirect. The token is never printed.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "release"))
import make_source_snapshot as snap  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "release", "linux"))
import engine_sources  # noqa: E402

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
NEEDS = {"administration": "write", "contents": "write", "workflows": "write"}
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
DESCRIPTION = "letitedit: a free video editor with your own AI inside. Its releases and their source."
SUMS = "SHA256SUMS.txt"
TOKEN_AGE = 50 * 60          # installation tokens last an hour; a fresh one before that
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Refused(SystemExit):
    def __init__(self, why):
        super().__init__("REFUSED: " + why)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def require_release_check(assets, path):
    installers = [row for row in assets if row["name"].lower().endswith(".exe")]
    if not installers:
        return
    if not path or os.path.basename(path) != "release-check.json":
        raise Refused("Windows --go needs --release-check <gate/release-check.json> from release_check.py")
    try:
        with open(path, encoding="utf-8-sig") as handle:
            receipt = json.load(handle)
        with open(os.path.join(os.path.dirname(path), "summary.json"), "rb") as handle:
            raw = handle.read()
        summary = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise Refused("Cannot read the release check or promotion summary: %s" % exc) from exc
    if not isinstance(receipt, dict) or receipt.get("passed") is not True or \
            receipt.get("summary_sha256") != hashlib.sha256(raw).hexdigest() or not isinstance(summary, dict):
        raise Refused("Missing, stale or failed release check; run release_check.py again")
    scan = summary.get("defender_scan")
    if summary.get("checks_ok") is not True and not (summary.get("checks_ok") is False and
            receipt.get("accepted_reruns") is True and any(summary.get(key) for key in
            ("unexpected_failures", "before_differences", "not_run"))):
        raise Refused("Promotion did not pass; run a fresh promotion check and release_check.py")
    if summary.get("mode") != "promote" or summary.get("error") or not isinstance(scan, dict) or \
            scan.get("passed") is not True or type(summary.get("started_at")) is not int or \
            not 0 < summary["started_at"] <= time.time() or receipt.get("started_at") != summary["started_at"] or \
            not re.fullmatch("[0-9a-f]{64}", str(receipt.get("exe_sha256"))) or receipt["exe_sha256"] != summary.get("exe_sha256"):
        raise Refused("Missing or failed Defender evidence; run a fresh promotion check and release_check.py")
    if any(row["sha256"] != receipt.get("installer_sha256") for row in installers):
        raise Refused("Windows installer SHA-256 differs from the passing release check; rescan this installer")


def git_env(token=None):
    """The environment every git command here runs in: no system or global config (so none of this PC's credential
    helpers can sign in as anyone), the helper list emptied anyway, no prompts, and the App's token as an HTTP header
    for github.com only."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith("GIT_") and k.upper() not in ("SSH_ASKPASS", "GCM_INTERACTIVE")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GCM_INTERACTIVE="never")
    pairs = [("credential.helper", ""), ("core.askPass", "")]
    if token:
        basic = base64.b64encode(("x-access-token:" + token).encode()).decode()
        pairs.append(("http.https://github.com/.extraHeader", "Authorization: Basic " + basic))
    env["GIT_CONFIG_COUNT"] = str(len(pairs))
    for i, (key, value) in enumerate(pairs):
        env["GIT_CONFIG_KEY_%d" % i], env["GIT_CONFIG_VALUE_%d" % i] = key, value
    return env


def run_git(args, token=None):
    """git with git_env(), started outside every repository (each command here names its --git-dir)."""
    return subprocess.run(["git", *args], env=git_env(token), capture_output=True, cwd=tempfile.gettempdir(),
                          creationflags=NO_WINDOW)


def check_git_isolation():
    """git here sees only this script's own settings: nothing from the system, the user or a repo."""
    got = run_git(["config", "--list", "--show-scope"])
    lines = [l for l in got.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
    other = [l for l in lines if not l.startswith("command\t")]
    if other:
        raise Refused("git still reads settings from outside this script:\n  " + "\n  ".join(other))
    if "command\tcredential.helper=" not in lines:
        raise Refused("git's credential helpers are not switched off")


class Release:
    """make_public_repo.py's folder, checked."""

    def __init__(self, folder, terms_path=snap.DEFAULT_TERMS, hash_files=True, dry=False):
        self.folder = os.path.abspath(folder)
        path = os.path.join(self.folder, "release.json")
        snap.require_file(path, "Make the folder with release/source/make_public_repo.py.")
        with open(path, encoding="utf-8-sig") as f:
            rec = json.load(f)
        if rec.get("format") != "letitedit-public-release/1":
            raise Refused("%s is not a public release record" % path)
        self.repo, self.tag, self.commit = rec["repo"], rec["tag"], rec["commit"]
        if not REPO_RE.match(self.repo) or not re.match(r"^v[0-9][0-9A-Za-z.+-]*$", self.tag):
            raise Refused("bad repo or tag in %s" % path)
        self.org, self.name = self.repo.split("/")
        self.gitdir = os.path.join(self.folder, "letitedit.git")
        self.assets = list(rec["assets"])
        if any(row["name"].endswith(".run") for row in self.assets) and not any(
                row["name"] == "LINUX-SOURCES.txt" for row in self.assets):
            raise Refused("a Linux release requires the LINUX-SOURCES.txt asset")
        for row in self.assets:
            tar = row["name"].replace("-linux-x86_64.run", "-linux-ubuntu-sources.tar")
            if row["name"].endswith(".run") and tar == row["name"]:
                raise Refused("%s is not a Linux package name" % tar)
            if row["name"].endswith(".run") and not any(a["name"] == tar for a in self.assets):
                raise Refused("a Linux release requires its tar of Ubuntu sources, %s" % tar)
            engine = tar.replace("-ubuntu-sources.tar", "-engine-sources.tar")
            if row["name"].endswith(".run") and any(a["name"] == engine for a in self.assets) != engine_sources.attached():
                raise Refused("engine-sources.tsv and this release differ on attaching the engine sources, %s" % engine)
            if row["name"].endswith(".dmg"):     # a Mac package: its .sha256 and the tar of its sources go with it
                mac = re.fullmatch(r"letitedit-([0-9][A-Za-z0-9.+-]*)-macos-arm64\.dmg", row["name"])
                if not mac:
                    raise Refused("%s is not a Mac package name" % row["name"])
                for need in (row["name"] + ".sha256", "letitedit-%s-macos-engine-sources.tar" % mac[1]):
                    if not any(a["name"] == need for a in self.assets):
                        raise Refused("a Mac release requires %s" % need)
        self.msys2 = rec["msys2_tar"]
        self.previous_commit = rec.get("previous_commit")
        self.rehearsal = rec.get("rehearsal", False)
        if self.rehearsal and not dry:
            raise Refused("A tagless rehearsal cannot be published")
        self.meta = rec.get("metadata") or {"description": DESCRIPTION, "homepage": "https://letitedit.app",
                                            "topics": []}
        self.check_repo(terms_path)
        for row in self.assets:
            snap.require_file(row["from"], "Restore the Release file or make the folder again.")
            if os.path.getsize(row["from"]) != row["bytes"] or (hash_files and sha256(row["from"]) != row["sha256"]):
                raise Refused("%s differs from release.json" % row["from"])
        for archive in (self.msys2 or {}).get("archives", []):
            snap.require_file(archive, "Restore the MSYS2 source archive.")
        self.names = sorted([r["name"] for r in self.assets] + ([self.msys2["name"]] if self.msys2 else []))

    def git(self, *args):
        got = run_git(["--git-dir", self.gitdir, *args])
        if got.returncode:
            raise Refused("git %s: %s" % (" ".join(args), got.stderr.decode("utf-8", "replace").strip()))
        return got.stdout.decode("utf-8", "replace").strip()

    def check_repo(self, terms_path):
        refs = self.git("for-each-ref", "--format=%(refname) %(objecttype) %(objectname)").splitlines()
        want = {"refs/heads/main"} if self.rehearsal else {"refs/heads/main", "refs/tags/" + self.tag}
        if {r.split()[0] for r in refs} != want:
            raise Refused("the repo should hold only main and %s: %s" % (self.tag, refs))
        if self.git("rev-parse", "refs/heads/main") != self.commit or \
                (not self.rehearsal and self.git("rev-parse", self.tag + "^{commit}") != self.commit):
            raise Refused("main and %s must both be the release commit %s" % (self.tag, self.commit))
        if self.previous_commit and self.git("rev-parse", self.commit + "^") != self.previous_commit:
            raise Refused("The preceding public main must be the parent of this release")
        if not self.rehearsal and self.git("cat-file", "-t", "refs/tags/" + self.tag) != "tag":
            raise Refused("%s must be an annotated tag" % self.tag)
        block, review = snap.load_terms(terms_path)
        if not block:
            raise Refused("no private terms loaded from %s" % terms_path)
        self.private_logins = {t.lower() for t in block + review if t}
        problems = snap.check_git(self.gitdir, block + review)
        if problems:
            raise Refused("the repo's git metadata:\n  " + "\n  ".join(problems))

    def msys2_tar(self, write):
        """The MSYS2 source archives as one tar, the same bytes every time (sorted, fixed times and owners)."""
        out = os.path.join(self.folder, "upload", self.msys2["name"])
        if not write:
            return out, None
        epoch = int(self.git("show", "-s", "--format=%ct", self.commit))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + ".part"
        with tarfile.open(tmp, "w", format=tarfile.USTAR_FORMAT) as tar:
            for archive in sorted(self.msys2["archives"], key=os.path.basename):
                info = tarfile.TarInfo(os.path.basename(archive))
                info.size, info.mtime, info.mode = os.path.getsize(archive), epoch, 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with open(archive, "rb") as f:
                    tar.addfile(info, f)
        os.replace(tmp, out)
        return out, sha256(out)


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def openssl():
    for path in (shutil.which("openssl"), r"C:\Program Files\Git\usr\bin\openssl.exe",
                 r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if path and os.path.isfile(path):
            return path
    raise Refused("no openssl found to sign the App's token (Git for Windows carries one)")


def app_jwt(app_id, key, now=None):
    """The App's own short token: RS256, issued a minute ago, good for nine minutes."""
    now = int(now if now is not None else time.time())
    head = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = b64url(json.dumps({"iat": now - 60, "exp": now + 540,
                              "iss": int(app_id) if str(app_id).isdigit() else str(app_id)},
                             separators=(",", ":")).encode())
    signed = (head + "." + body).encode()
    got = subprocess.run([openssl(), "dgst", "-sha256", "-sign", key], input=signed, capture_output=True,
                         creationflags=NO_WINDOW)
    if got.returncode or not got.stdout:
        raise Refused("openssl could not sign with %s: %s" % (key, got.stderr.decode("utf-8", "replace").strip()))
    return signed.decode() + "." + b64url(got.stdout)


class LiveGitHub:
    """GitHub's REST API with the App's credentials, every request printed (never a token)."""

    def __init__(self, app_id, key, say):
        self.app_id, self.key, self.say = app_id, key, say
        self.token, self.minted, self.scope = None, 0.0, None

    def send(self, method, url, body=None, auth="token", upload=None, accept="application/vnd.github+json"):
        self.say("  -> %s %s%s" % (method, url, "" if body is None else " " + json.dumps(body, sort_keys=True)))
        headers = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "letitedit-release"}
        data = None
        if upload:
            headers["Content-Type"] = "application/octet-stream"
            headers["Content-Length"] = str(os.path.getsize(upload))
            data = open(upload, "rb")
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        if auth == "jwt":
            req.add_unredirected_header("Authorization", "Bearer " + app_jwt(self.app_id, self.key))
        elif auth == "token":
            req.add_unredirected_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=3600 if upload else 120) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        finally:
            if upload:
                data.close()
        if accept != "application/vnd.github+json":
            return status, raw
        try:
            return status, json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            return status, raw.decode("utf-8", "replace")

    def mint(self, installation, repo=None):
        if self.token and self.scope == (installation, repo) and time.time() - self.minted < TOKEN_AGE:
            return
        body = {"repositories": [repo]} if repo else None
        status, got = self.send("POST", "%s/app/installations/%s/access_tokens" % (API, installation), body,
                                auth="jwt")
        if status != 201:
            raise Refused("GitHub did not give the App a token (%s): %s" % (status, got))
        self.token, self.minted, self.scope = got["token"], time.time(), (installation, repo)
        self.say("     (a new token for the App, good for an hour%s)" % (", for %s only" % repo if repo else ""))


class DryGitHub:
    """Prints each request and answers as GitHub would for a repository that doesn't exist yet."""

    def __init__(self, rel, say):
        self.rel, self.say, self.draft_assets = rel, say, []

    def send(self, method, url, body=None, auth="token", upload=None, accept="application/vnd.github+json"):
        how = {"jwt": "the App's key", "token": "the App's token", None: "no sign-in"}[auth]
        extra = "" if body is None else " " + json.dumps(body, sort_keys=True)
        if upload:
            extra = " <%s, %d bytes>" % (os.path.basename(upload), os.path.getsize(upload)) \
                if os.path.exists(upload) else " <%s>" % os.path.basename(upload)
        self.say("  would send %s %s%s (%s)" % (method, url, extra, how))
        path = urllib.parse.urlparse(url).path
        org, name, tag = self.rel.org, self.rel.name, self.rel.tag
        if path == "/app":
            return 200, {"slug": "<the App>", "owner": {"login": org, "type": "Organization"}}
        if path == "/orgs/%s/installation" % org:
            return 200, {"id": "<installation>", "permissions": dict(NEEDS, metadata="read"),
                         "repository_selection": "all"}
        if path.endswith("/access_tokens"):
            return 201, {"token": "<token>"}
        if self.rel.previous_commit and method == "GET":
            if path == "/repos/%s/%s" % (org, name):
                return 200, {"private": False}
            if path == "/repos/%s/%s/git/ref/heads/main" % (org, name):
                return 200, {"object": {"sha": self.rel.previous_commit}}
        if method == "GET" and path in ("/repos/%s/%s" % (org, name), "/repos/%s/%s/git/ref/heads/main" % (org, name),
                                         "/repos/%s/%s/releases/tags/%s" % (org, name, tag)):
            return 404, None
        if method == "GET" and path.endswith("/releases"):
            return 200, []
        if method == "POST" and path == "/orgs/%s/repos" % org:
            return 201, {"private": True, "owner": {"login": org}}
        if method == "POST" and path.endswith("/releases"):
            return 201, {"id": "<draft>", "assets": []}
        return {"POST": 201, "DELETE": 204}.get(method, 200), {}

    def mint(self, installation, repo=None):
        if getattr(self, "scope", None) == (installation, repo):
            return                         # a dry run takes no time: the token it would have is still fresh
        self.scope = (installation, repo)
        body = {"repositories": [repo]} if repo else None
        self.send("POST", "%s/app/installations/%s/access_tokens" % (API, installation), body, auth="jwt")


def shown_people(rel, anonymous):
    """Who the organization shows to anyone signed out: its public members and its followers (a follow is public
    and ties that account to the organization). Returns (how many, how many are private accounts: a login that is
    one of the private terms). Never returns the logins themselves, so a log can't repeat a private one."""
    seen, private = 0, 0
    for url in ("%s/orgs/%s/public_members?per_page=100" % (API, rel.org),
                "%s/users/%s/followers?per_page=100" % (API, rel.org)):
        status, got = anonymous.send("GET", url, auth=None)
        if status == 200 and isinstance(got, list):
            seen += len(got)
            private += sum(1 for p in got if str(p.get("login", "")).lower() in rel.private_logins)
    return seen, private


UNFOLLOW = ("a private account follows the organization or is a public member of it: signed in as that account, "
            "open https://github.com/%s and click Unfollow (and keep its membership private), then run again")


def check(status, got, want, what):
    if status not in want:
        raise Refused("%s: GitHub answered %s: %s" % (what, status, got))
    return got


def publish(rel, gh, push, say, keep_private=False, wait_s=2700, poll_s=20, sleep=time.sleep, dry=False,
            anonymous=None, owner_may_follow=False):
    org, name, tag, repo = rel.org, rel.name, rel.tag, "/repos/" + rel.repo
    settings = rel.meta.get("settings") or {}
    anonymous = anonymous or gh

    say("1. The App")
    app = check(*gh.send("GET", API + "/app", auth="jwt"), (200,), "reading the App")
    owner = app.get("owner") or {}
    if owner.get("type") != "Organization" or owner.get("login", "").lower() != org.lower():
        raise Refused("the App belongs to %s (%s), not the organization %s: make it under the organization's "
                      "own settings" % (owner.get("login"), owner.get("type"), org))
    say("   %s[bot], owned by the organization %s" % (app.get("slug"), org))
    inst = check(*gh.send("GET", "%s/orgs/%s/installation" % (API, org), auth="jwt"), (200,),
                 "finding the App's installation on %s" % org)
    perms = inst.get("permissions") or {}
    missing = [p for p, level in NEEDS.items() if perms.get(p) != level]
    if missing:
        raise Refused("the App needs %s: read and write" % ", ".join(missing))
    extra = sorted(set(perms) - set(NEEDS) - {"metadata"})
    if extra:
        say("   note: the App also has %s, which publishing doesn't need" % ", ".join(extra))

    say("2. The repository %s" % rel.repo)
    gh.mint(inst["id"])
    status, got = gh.send("GET", API + repo)
    if status == 404:
        if rel.previous_commit:
            raise Refused("The preceding release's repository could not be found")
        got = check(*gh.send("POST", "%s/orgs/%s/repos" % (API, org), {
            "name": name, "private": True, "description": rel.meta["description"], "homepage": rel.meta["homepage"],
            "has_issues": settings.get("has_issues", True), "has_projects": settings.get("has_projects", False),
            "has_wiki": settings.get("has_wiki", False), "auto_init": False}), (201,), "creating the repository")
        say("   created, private")
    else:
        check(status, got, (200,), "reading the repository")
        if keep_private and not got.get("private"):
            raise Refused("--keep-private needs a private repository")
        say("   there already (%s)" % ("private" if got.get("private") else "public"))
    was_public = got.get("private") is False
    if was_public and not owner_may_follow and shown_people(rel, anonymous)[1]:
        raise Refused(UNFOLLOW % org + " (or pass --owner-may-follow if the owner chose to)")
    gh.mint(inst["id"], name)
    status, ref = gh.send("GET", "%s%s/git/ref/heads/main" % (API, repo))
    if rel.previous_commit and status != 200:
        raise Refused("The preceding public main is missing")
    if status == 200 and ref.get("object", {}).get("sha") not in {rel.commit, rel.previous_commit or rel.commit}:
        raise Refused("the repository's main is %s, not this release's %s" % (ref.get("object", {}).get("sha"),
                                                                              rel.commit))
    if status not in (200, 404, 409):
        check(status, ref, (200, 404, 409), "reading main")

    if rel.meta.get("topics"):
        check(*gh.send("PUT", "%s%s/topics" % (API, repo), {"names": rel.meta["topics"]}), (200,),
              "setting the topics")
    if "has_discussions" in settings:      # not taken when a repository is created
        check(*gh.send("PATCH", API + repo, {"has_discussions": settings["has_discussions"]}), (200,),
              "switching Discussions")
    defer_main = was_public and bool(rel.previous_commit)
    if defer_main:
        say("3. Keep the existing download page until the new Release is verified")
    else:
        say("3. Push main")
        push(["%s:refs/heads/main" % rel.commit])

    status, published = gh.send("GET", "%s%s/releases/tags/%s" % (API, repo, tag))
    if status == 200:
        say("4-5. The Release %s is there already" % tag)
    else:
        check(status, published, (404,), "looking for the Release")
        say("4. The draft release staging-%s and its files" % tag)
        listing = check(*gh.send("GET", "%s%s/releases?per_page=100" % (API, repo)), (200,), "listing releases")
        drafts = [r for r in listing if r.get("draft") and r.get("name") == "staging-" + tag]
        if len(drafts) > 1:
            raise Refused("more than one draft named staging-%s" % tag)
        if drafts:
            draft = drafts[0]
        else:
            draft = check(*gh.send("POST", "%s%s/releases" % (API, repo), {
                "tag_name": "staging-" + tag, "name": "staging-" + tag, "draft": True, "target_commitish": "main",
                "body": "The files waiting for %s. A draft is not public." % tag}), (201,), "making the draft")
        local = {r["name"]: r["from"] for r in rel.assets}
        if rel.msys2:
            tar, tar_sha = rel.msys2_tar(write=not dry)
            local[rel.msys2["name"]] = tar
            rel.built_tar = (tar, tar_sha)
            if dry:
                say("   would write %s (%d MSYS2 source archives in one tar)" % (tar, len(rel.msys2["archives"])))
        expected_digests = {r["name"]: "sha256:" + r["sha256"] for r in rel.assets}
        have = {a["name"]: a for a in draft.get("assets") or []}
        for asset in draft.get("assets") or []:
            ok = asset["name"] in local and asset.get("state") == "uploaded" and \
                os.path.exists(local[asset["name"]]) and asset.get("size") == os.path.getsize(local[asset["name"]])
            if ok and (defer_main or asset["name"].lower().endswith(".exe")) and asset["name"] in expected_digests:
                ok = asset.get("digest") == expected_digests[asset["name"]]
            if not ok:
                check(*gh.send("DELETE", "%s%s/releases/assets/%s" % (API, repo, asset["id"])), (204,),
                      "removing %s from the draft" % asset["name"])
                have.pop(asset["name"], None)
        for asset_name in rel.names:
            if asset_name in have:
                say("   %s is in the draft already" % asset_name)
                continue
            gh.mint(inst["id"], name)      # a fresh token when the last one is near its hour: uploads are long
            uploaded = check(*gh.send("POST", "%s%s/releases/%s/assets?name=%s" % (UPLOADS, repo, draft["id"], asset_name),
                                      upload=local[asset_name]), (201,), "uploading %s" % asset_name)
            if not dry and asset_name.lower().endswith(".exe") and uploaded.get("digest") != expected_digests[asset_name]:
                raise Refused("Uploaded installer digest differs or is missing; not pushing the tag")

        say("5. Push the tag %s (the workflow publishes the Release)" % tag)
        gh.mint(inst["id"], name)
        push(["refs/tags/%s:refs/tags/%s" % (tag, tag)])
        if dry:
            say("   would wait up to %d min for the Release" % (wait_s // 60))
            published = {"assets": [{"name": n} for n in rel.names + [SUMS]], "prerelease": True,
                         "author": {"login": "github-actions[bot]"}, "html_url": "https://github.com/%s/releases/"
                                                                                 "tag/%s" % (rel.repo, tag)}
        else:
            waited = 0
            while True:
                status, published = gh.send("GET", "%s%s/releases/tags/%s" % (API, repo, tag))
                if status == 200:
                    break
                if waited >= wait_s:
                    raise Refused("no Release %s after %d min: look at the repository's Actions tab" % (
                        tag, wait_s // 60))
                sleep(poll_s)
                waited += poll_s
                gh.mint(inst["id"], name)

    say("6. Check the Release")
    if not dry:
        verify(rel, gh, published, repo)
    say("   %s" % published.get("html_url"))

    if defer_main:
        gh.mint(inst["id"], name)
        say("   Fast-forward main to the checked download page")
        push(["%s:refs/heads/main" % rel.commit])
    if keep_private:
        say("7. Kept private (--keep-private)")
        status, seen = anonymous.send("GET", API + repo, auth=None)
        if status == 200:
            raise Refused("the repository can be read without signing in, but it should still be private")
        seen, private = shown_people(rel, anonymous)
        if private:
            say("   WARNING: " + UNFOLLOW % org)
        elif seen:
            say("   the organization shows %d public members or followers, none of them private" % seen)
        say("   not readable without signing in. Look at it signed in to GitHub, then run again without "
            "--keep-private to make it public.")
        return published
    say("7. Check the public repository" if was_public else "7. Make the repository public")
    if shown_people(rel, anonymous)[1]:
        if not owner_may_follow:
            raise Refused(UNFOLLOW % org + " (or pass --owner-may-follow if the owner chose to)")
        say("   a private account follows the organization or is a public member of it: the owner's choice "
            "(--owner-may-follow)")
    if not was_public:
        check(*gh.send("PATCH", API + repo, {"private": False}), (200,), "making the repository public")
    if not dry:
        for _ in range(10):
            status, seen = anonymous.send("GET", API + repo, auth=None)
            if status == 200 and seen.get("private") is False:
                break
            sleep(6)
        else:
            raise Refused("the repository isn't readable without signing in yet")
    if rel.meta.get("fork_pr_approval"):   # whose pull requests' workflow runs wait for an owner's approval
        status, got = gh.send("PUT", "%s%s/actions/permissions/fork-pr-contributor-approval" % (API, repo),
                              {"approval_policy": rel.meta["fork_pr_approval"]})
        if status not in (200, 204):
            say("   WARNING: the workflow approval setting wasn't taken (%s: %s); GitHub's default already asks "
                "approval for first-time contributors. Set it in the repository's Settings > Actions." % (status, got))
    if shown_people(rel, anonymous)[1] and not owner_may_follow:
        say("   WARNING: " + UNFOLLOW % org)
    say("   public: https://github.com/%s" % rel.repo)
    say("   the installer: https://github.com/%s/releases/download/%s/%s" % (rel.repo, tag, rel.assets[0]["name"]))
    return published


def verify(rel, gh, release, repo):
    """The Release holds exactly the files from this PC plus SHA256SUMS.txt, and their SHA-256s match ours."""
    if release.get("draft") or not release.get("prerelease") == any(x in rel.tag for x in ("-alpha", "-beta", "-rc")):
        raise Refused("the Release's draft or pre-release flag is wrong")
    if (release.get("author") or {}).get("login") != "github-actions[bot]":
        raise Refused("the Release was made by %s, not github-actions[bot]" % (release.get("author") or {}).get("login"))
    got = {a["name"]: a for a in release.get("assets") or []}
    if sorted(got) != sorted(rel.names + [SUMS]):
        raise Refused("the Release's files are %s" % sorted(got))
    want = {r["name"]: r["sha256"] for r in rel.assets}
    tar = getattr(rel, "built_tar", (None, None))
    if tar[1]:
        want[rel.msys2["name"]] = tar[1]
    status, raw = gh.send("GET", "%s%s/releases/assets/%s" % (API, repo, got[SUMS]["id"]),
                          accept="application/octet-stream")
    check(status, raw, (200,), "reading %s" % SUMS)
    sums = {}
    for line in raw.decode("utf-8").splitlines():
        if line.strip():
            digest, fname = line.split(None, 1)
            sums[fname.lstrip("*")] = digest
    for fname, digest in want.items():
        if sums.get(fname) != digest:
            raise Refused("%s's SHA-256 on GitHub (%s) is not this PC's (%s)" % (fname, sums.get(fname), digest))
    for r in rel.assets:
        if got[r["name"]].get("size") != r["bytes"]:
            raise Refused("%s's size on GitHub differs" % r["name"])
    for fname in sorted(set(rel.names) - set(want)):
        if fname not in sums:
            raise Refused("%s is missing from %s" % (fname, SUMS))
    status, listing = gh.send("GET", "%s%s/releases?per_page=100" % (API, repo))
    if any(r.get("draft") and r.get("name") == "staging-" + rel.tag for r in listing or []):
        raise Refused("the draft staging-%s is still there" % rel.tag)


def make_pusher(rel, say, dry, gh):
    url = "https://github.com/%s.git" % rel.repo

    def push(refspecs):
        shown = "git --git-dir %s push --porcelain %s %s   (no credential helper; the App's token as a header)" % (
            rel.gitdir, url, " ".join(refspecs))
        if dry:
            say("  would run " + shown)
            return
        say("  -> " + shown)
        got = run_git(["--git-dir", rel.gitdir, "push", "--porcelain", url, *refspecs], token=gh.token)
        text = (got.stdout + got.stderr).decode("utf-8", "replace")
        if gh.token and gh.token in text:
            text = text.replace(gh.token, "<token>")
        if got.returncode:
            raise Refused("git push failed:\n" + text)
        say("     " + "\n     ".join(l for l in text.splitlines() if l.strip()))
    return push


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--public", required=True, help="the folder make_public_repo.py wrote (with release.json)")
    ap.add_argument("--release-check", help="passing release-check.json beside the promotion summary (Windows --go)")
    ap.add_argument("--app-id", help="the organization's GitHub App: its App ID or Client ID")
    ap.add_argument("--key", help="the App's private key (.pem), kept outside every repository")
    ap.add_argument("--go", action="store_true", help="really publish (without it: a dry run that sends nothing)")
    ap.add_argument("--keep-private", action="store_true", help="stop before making the repository public")
    ap.add_argument("--owner-may-follow", action="store_true",
                    help="go public even though a private account follows the organization or is a public member "
                         "of it (the owner's own choice; the follow itself is public)")
    ap.add_argument("--wait-min", type=int, default=45, help="how long to wait for the workflow (minutes)")
    ap.add_argument("--private-terms", default=snap.DEFAULT_TERMS)
    a = ap.parse_args(argv)
    dry = not a.go
    out("letitedit publish: %s" % ("DRY RUN, nothing is sent" if dry else "LIVE"))
    if not dry:
        if not (a.app_id and a.key and os.path.isfile(a.key)):
            raise Refused("--go needs --app-id and --key (the App's .pem)")
        key = os.path.abspath(a.key)
        inside = os.path.normcase(os.path.commonpath([key, ROOT])) == os.path.normcase(ROOT)
        if inside and subprocess.run(["git", "-C", ROOT, "check-ignore", "-q", key], capture_output=True,
                                     creationflags=NO_WINDOW).returncode != 0:
            raise Refused("keep the App's key outside the repository or in a git-ignored file (%s)" % key)
    check_git_isolation()
    out("git here reads no system or user settings: no credential helper, no one's sign-in")
    rel = Release(a.public, a.private_terms, dry=dry)
    if not dry:
        require_release_check(rel.assets, a.release_check)
    out("%s -> github.com/%s, commit %s, files: %s" % (rel.tag, rel.repo, rel.commit[:10], ", ".join(rel.names)))
    gh = DryGitHub(rel, out) if dry else LiveGitHub(a.app_id, key, out)
    publish(rel, gh, make_pusher(rel, out, dry, gh), out, keep_private=a.keep_private, wait_s=a.wait_min * 60,
            dry=dry, owner_may_follow=a.owner_may_follow)
    out("dry run done: nothing was sent" if dry else "done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
