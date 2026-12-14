"""Files an unattended editing stage can open. Grants come from the launcher, never from prompt text."""
from __future__ import annotations

import io
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from letitedit.core import host, paths

ENV = 'LETITEDIT_STAGE_FILES'
GUIDANCE = ("You can read this stage's artifacts, installed letitedit skills, supplied files and outputs created "
            "for this stage. Use letitedit_stage_read for text, images or folder listings and the editing tools for media.")
DENIED = 'This file is private or outside this unattended stage. ' + GUIDANCE
TEXT_ARTIFACTS = {'.json', '.jsonl', '.md', '.txt', '.csv', '.tsv', '.srt', '.vtt', '.yaml', '.yml', '.ass'}
# Code a session may save in its own scratch folder to hand to a code tool by path (a code scene's script, a motion
# page, a graphic's draw code, an edit list for letitedit_import). Never in the project's own artifact folder, where
# saved scene revisions live.
CODE_TEXT = {'.js', '.mjs', '.html', '.htm', '.css', '.py', '.svg', '.glsl', '.frag', '.vert', '.edl', '.otio', '.xml'}
OWNER_FILES = {'session-runner.json', 'studio-sources.json', 'studio-request.txt', 'new-video-request.json'}
PRIVATE_FILES = {'.env', '.netrc', '.npmrc', 'auth.json', 'settings.local.json', 'mcp.json', 'credentials',
                 'credentials.json', '.git-credentials', 'cookies', 'cookies.sqlite', 'login data', 'logins.json', 'key4.db'}
PRIVATE_NAMES = {'.env', '.ssh', '.aws', '.azure', '.gnupg', '.gemini', '.codex', '.t3', '.t3code',
                 '.antigravity', 'antigravity', 'antigravity ide', 'antigravity-cli', '.antigravity-server',
                 't3 code', 't3code', 't3-code', 'settings.local.json', 'auth.json', '.netrc', '.npmrc',
                 '.git', '.agents', 'user data', 'google-chrome', 'chromium', 'microsoft-edge', 'firefox',
                 'brave-browser', 'vivaldi', 'opera software', 'safari', '.mozilla', 'chrome', 'keychains', 'mcp.json'}
# Credential files by their own file name (an OAuth client's token.json or access_token.json, a client secret, a
# credentials file); folder names and ordinary documents ("token list.md") are never guessed at.
CREDENTIAL_FILE = re.compile(r'^(?:.*[_.-])?(?:access|refresh|auth|api|bearer|oauth|id)?[_-]?tokens?\.(?:json|txt|ya?ml)$'
                             r'|^client_secrets?[\w.-]*\.json$|^credentials?(?:\.\w+)?$|\.token$', re.I)
# Folders below an artifact root that their tools own: a saved code scene's revisions are never written natively.
OWNER_DIRS = {'scenes'}
# A path part a shell or provider could expand into another place ($HOME, ${HOME}, %USERPROFILE%).
VARIABLE = re.compile(r'\$\{?[A-Za-z_]|%[A-Za-z_][\w()]*%')


def _named_private(part):
    part = part.lower()
    return part in PRIVATE_NAMES or part.startswith(('.claude', '.env.'))


def _private(path):
    """Inside a capability: the explicit private names and variable spellings, never guesses from ordinary names
    (a "Budget $5" or "password-reset" folder in a project is the person's own)."""
    return any(_named_private(p) or VARIABLE.search(p) or ':' in p for p in path.parts)


# Credential stores whose own names are ordinary words, as runs of path parts (lower case) found anywhere in a path:
# GitHub CLI's hosts.yml, Docker, Kubernetes, gcloud, rclone, package registries, cloud CLIs, keyrings and password
# managers (Linux, macOS and Windows spellings).
CREDENTIAL_STORES = (('gh', 'hosts.yml'), ('github cli',), ('.config', 'gh'), ('.config', 'hub'),
                     ('.config', 'git', 'credentials'), ('.git-credentials',), ('.netrc',), ('_netrc',), ('.npmrc',),
                     ('.docker',), ('.kube',), ('.config', 'gcloud'),
                     ('appdata', 'roaming', 'gcloud'), ('.config', 'rclone'), ('appdata', 'roaming', 'rclone'),
                     ('rclone.conf',), ('.pypirc',), ('.terraform.d',), ('.cargo', 'credentials'),
                     ('.cargo', 'credentials.toml'), ('.m2', 'settings.xml'), ('.gradle', 'gradle.properties'),
                     ('.config', 'op'), ('.oci',), ('.boto',), ('.s3cfg',), ('.config', 'doctl'),
                     ('.config', 'heroku'), ('.wrangler',), ('.config', '.wrangler'),
                     ('.ssh',), ('.aws',), ('.azure',), ('.gnupg',),
                     ('keyrings',), ('kwalletd',), ('.password-store',), ('microsoft', 'credentials'),
                     ('microsoft', 'protect'), ('microsoft', 'vault'), ('1password',), ('bitwarden',),
                     ('keepassxc',), ('keepass',), ('lastpass',), ('dashlane',))
# Where those stores live when the person moved them; each variable may name a folder or a file (KUBECONFIG a list).
CREDENTIAL_STORE_ENV = ('GH_CONFIG_DIR', 'DOCKER_CONFIG', 'KUBECONFIG', 'AWS_SHARED_CREDENTIALS_FILE', 'AWS_CONFIG_FILE',
                        'CLOUDSDK_CONFIG', 'AZURE_CONFIG_DIR', 'GNUPGHOME', 'PASSWORD_STORE_DIR', 'NETRC',
                        'NPM_CONFIG_USERCONFIG', 'RCLONE_CONFIG')


def _credential_store(parts):
    return any(parts[i:i + len(run)] == list(run) for run in CREDENTIAL_STORES for i in range(len(parts)))


def _private_store_named(path):
    """A private store by name anywhere in a path (a copied browser profile, a project's own .aws folder, GitHub
    CLI's hosts.yml). A T3 Code worktree checkout is not one."""
    parts = [p.lower() for p in path.parts]
    return _credential_store(parts) or any(_named_private(p) and not (p == '.t3' and parts[i + 1:i + 2] == ['worktrees'])
                                           for i, p in enumerate(parts))


def _credential_store_env():
    """The stores CREDENTIAL_STORE_ENV names on this PC. A value that is a drive or the home folder itself is
    ignored (it would make everything private, which no store means)."""
    home = Path.home()
    found = []
    for name in CREDENTIAL_STORE_ENV:
        for value in (os.environ.get(name) or '').split(os.pathsep):
            value = value.strip().strip('"')
            if value:
                store = Path(value).expanduser()
                if store.is_absolute() and store != Path(store.anchor) and store.resolve() != home.resolve():
                    found.append(store)
    return found


def _private_stores():
    home = Path.home()
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    local = Path(os.environ.get('LOCALAPPDATA') or home / 'AppData/Local')
    roaming = Path(os.environ.get('APPDATA') or home / 'AppData/Roaming')
    return [home / n for n in ('.ssh', '.aws', '.azure', '.gnupg', '.gemini', '.codex', '.claude', '.mozilla',
                               '.antigravity', '.antigravity-server', '.t3code')] + [
        config / n for n in ('google-chrome', 'chromium', 'microsoft-edge', 'BraveSoftware', 'vivaldi',
                             'Antigravity', 'T3 Code')] + [
        local / n for n in ('Google/Chrome', 'Microsoft/Edge', 'BraveSoftware', 'Chromium', 'Vivaldi')] + [
        roaming / n for n in ('Mozilla/Firefox', 'Opera Software', 'Antigravity', 'T3 Code')] + [
        home / 'Library' / n for n in ('Keychains', 'Safari', 'Application Support/Google/Chrome',
                                       'Application Support/Firefox', 'Application Support/Microsoft Edge',
                                       'Application Support/BraveSoftware', 'Application Support/Antigravity',
                                       'Application Support/T3 Code')] + _credential_store_env()


def _literal(value, cwd):
    """Reject device paths, streams, wildcards and ambiguous drive-relative spellings before touching the filesystem."""
    if not isinstance(value, (str, Path)) or not str(value):
        raise ValueError(DENIED)
    text = os.fspath(value)
    if text.replace('\\', '/').startswith(('//?/', '//./')) or any(c in text for c in '\0*?'):
        raise ValueError(DENIED)
    try:
        path = Path(text).expanduser()
    except RuntimeError as exc:
        raise ValueError(DENIED) from exc
    parts = path.parts[1:] if path.anchor else path.parts
    if path.anchor and not path.is_absolute():
        raise ValueError(DENIED)
    if os.name == 'nt':
        is_reserved = getattr(os.path, 'isreserved', None) or (lambda p: Path(p).is_reserved())
        if any(':' in p or is_reserved(p) or p != '..' and p.endswith((' ', '.')) for p in parts):
            raise ValueError(DENIED)
    return path if path.is_absolute() else cwd / path


class StageFiles:
    """Read folders, exact read-only inputs, and writable artifact folders are separate capabilities."""

    def __init__(self, cwd, *, artifacts=(), folders=(), files=(), private=(), results=None, grants=None,
                 writable_files=(), review_grants=None, claude_projects=None, claude_session=None,
                 linked_inputs=None, scratch=None, claude_projects_link=None, _pinned=False):
        # A saved manifest contains the original targets. Loading it must never follow a replacement junction.
        pin = Path if _pinned else lambda p: Path(p).resolve()
        self.cwd = pin(cwd)
        self.artifacts = tuple(pin(p) for p in artifacts)
        self.folders = tuple(pin(p) for p in folders)
        self.files = frozenset(pin(p) for p in files if p and Path(p).is_absolute())
        self.writable_files = frozenset(pin(p) if _pinned else Path(p).parent.resolve() / Path(p).name
                                        for p in writable_files)
        stores = private if _pinned else [*private, *_private_stores()]
        self.private = tuple({q for p in stores if p for q in (Path(p).absolute(), pin(p))})
        self.results = pin(results) if results else None
        self.scratch = pin(scratch) if scratch else None
        self.grants = pin(grants) if grants else None
        self.review_grants = pin(review_grants) if review_grants else None
        self.claude_projects = pin(claude_projects) if claude_projects else None
        # The spelling Claude uses when its config folder is a link to elsewhere (the resolved folder is pinned above).
        self.claude_projects_link = (Path(claude_projects_link) if claude_projects_link else
                                     Path(claude_projects).absolute() if claude_projects and not _pinned else None)
        self.claude_session = claude_session
        self.linked_inputs = dict(linked_inputs or {})
        if not _pinned:
            for path in self.files:
                try:
                    info = path.stat()
                except OSError:
                    continue
                if info.st_nlink > 1 and info.st_ino and stat.S_ISREG(info.st_mode):
                    self.linked_inputs[os.path.normcase(str(path))] = [info.st_dev, info.st_ino]

    def _in_store(self, path):
        if any(path.is_relative_to(p) for p in self.private):
            return True
        home = Path.home()
        if path.is_relative_to(home):
            parts = path.relative_to(home).parts
            if parts and (parts[0].lower().startswith('.claude') or parts[0].lower() == '.t3' and
                          (len(parts) < 2 or parts[1].lower() != 'worktrees')):
                return True
        if _private_store_named(path):
            return True
        name = path.name.lower()
        return (name in PRIVATE_FILES or name.startswith('.env.') or name.endswith(('.pem', '.key', '.kdbx'))
                or re.fullmatch(r'id_[a-z0-9]+', name) is not None or CREDENTIAL_FILE.search(name) is not None)

    def _issued(self, entry):
        """The issuer writes the canonical target into a receipt named for that same target."""
        try:
            if entry.suffix not in ('.file', '.folder', '.listing') or entry.is_symlink():
                return None
            issued = Path(json.loads(entry.read_text(encoding='utf-8-sig')))
            if issued.is_absolute() and entry.name == paths.stage_grant_name(issued, entry.suffix):
                return issued
        except (ValueError, OSError, TypeError):
            pass
        return None

    def _saved_claude_result(self, path, directory):
        # Claude names the project slug itself. Its own session log identifies the session under that slug.
        base = next((b for b in (self.claude_projects, self.claude_projects_link) if b and path.is_relative_to(b)), None)
        if base is None:
            return False
        parts = path.relative_to(base).parts
        return (len(parts) == (3 if directory else 4) and parts[1] == self.claude_session and
                parts[2] == 'tool-results' and (directory or not _private(Path(parts[3]))) and
                (self.claude_projects / parts[0] / (parts[1] + '.jsonl')).is_file())

    def _authorised_share(self, raw):
        """A UNC path on a share this stage was already given (a selected clip, a granted folder): resolving its
        spelling (an 8.3 short name) contacts no new server."""
        share = os.path.normcase(raw.drive)
        given = (*self.files, *self.folders, *self.artifacts, *self.writable_files)
        return any(os.path.normcase(p.drive) == share for p in given)

    def _granted(self, path, *, write, directory):
        roots = self.artifacts if write else self.artifacts + self.folders
        if self._in_store(path):
            return not write and self._saved_claude_result(path, directory)
        if not directory and path in self.writable_files:
            return True
        if any(path.is_relative_to(root) and not _private(path.relative_to(root)) for root in roots):
            return True
        if write:
            return False
        if not directory and (path in self.files or path.parent == self.results and
                              re.fullmatch(r'[0-9a-f]{32}\.result\.json', path.name)):
            return True
        for ledger in filter(None, (self.grants, self.review_grants)):
            suffix = '.listing' if directory else '.file'
            if self._issued(ledger / paths.stage_grant_name(path, suffix)) == path:
                return True
            for folder in (path, *path.parents):
                if (not _private(path.relative_to(folder)) and
                        self._issued(ledger / paths.stage_grant_name(folder, '.folder')) == folder):
                    return True
        return False

    def path(self, value, *, write=False, directory=False):
        try:
            raw = _literal(value, self.cwd)
            if self._in_store(raw) and (write or not self._saved_claude_result(raw, directory)):
                raise ValueError
            # Never connect to an unsolicited UNC share to resolve its spelling.
            if raw.drive.startswith('\\\\') and not (self._authorised_share(raw) or
                                                    self._granted(raw, write=write, directory=directory)):
                raise ValueError
            target = raw.resolve()
            if not self._granted(target, write=write, directory=directory):
                raise ValueError
            if write and (raw in self.files or target in self.files or any(target.is_relative_to(r) for r in self.folders)
                          or target.name.lower() in OWNER_FILES or not self._writable_kind(target)
                          or any(target.is_relative_to(r) and target.relative_to(r).parts[:1] and
                                 target.relative_to(r).parts[0].lower() in OWNER_DIRS for r in self.artifacts)):
                raise ValueError
            try:
                info = target.stat()
            except FileNotFoundError:
                if not directory:
                    return target
                raise
            if directory and stat.S_ISDIR(info.st_mode):
                return target
            if not directory and stat.S_ISREG(info.st_mode):
                identity = self.linked_inputs.get(os.path.normcase(str(target)))
                if info.st_nlink <= 1 or not write and identity == [info.st_dev, info.st_ino]:
                    return target
        except (OSError, ValueError, RuntimeError):
            pass
        raise ValueError(DENIED)

    def _writable_kind(self, target):
        suffix = target.suffix.lower()
        return suffix in TEXT_ARTIFACTS or (suffix in CODE_TEXT and self.scratch is not None
                                            and target.is_relative_to(self.scratch))

    def inventory(self):
        """Exact regular files for Codex. Never grant a whole directory or follow a linked directory during a scan."""
        def granted_dir(path):
            try:
                return self.path(path, directory=True) == path
            except ValueError:
                return False

        folders = list(self.artifacts + self.folders)
        for ledger in filter(None, (self.grants, self.review_grants)):
            for entry in ledger.iterdir():
                issued = self._issued(entry)
                if issued is None:
                    continue
                if entry.suffix == '.file':
                    yield issued
                elif entry.suffix == '.folder':
                    folders.append(issued)
        for root in filter(granted_dir, folders):
            for parent, dirs, files in os.walk(root):
                base = Path(parent)
                dirs[:] = [d for d in dirs if granted_dir(base / d)]
                for name in files:
                    yield base / name
        yield from self.files | self.writable_files
        if self.results:
            yield from self.results.glob('*.result.json')

    def save(self, path):
        value = {key: list(map(str, getattr(self, key)))
                 for key in ('artifacts', 'folders', 'files', 'private', 'writable_files')}
        value.update(cwd=str(self.cwd), results=str(self.results) if self.results else None,
                     scratch=str(self.scratch) if self.scratch else None,
                     grants=str(self.grants) if self.grants else None, linked_inputs=self.linked_inputs,
                     review_grants=str(self.review_grants) if self.review_grants else None,
                     claude_projects=str(self.claude_projects) if self.claude_projects else None,
                     claude_session=self.claude_session,
                     claude_projects_link=str(self.claude_projects_link) if self.claude_projects_link else None)
        Path(path).write_text(json.dumps(value), encoding='utf-8')

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding='utf-8-sig')), _pinned=True)

    def private_argument(self, value):
        """The first path inside a tool's arguments (nested lists and dicts, file:// links included) that names a
        private store, as given or resolved; None when there is none. A tool that opens a path itself (a picture to
        look at, a text file to inline) is screened before it reads anything."""
        from urllib.parse import unquote, urlparse
        from urllib.request import url2pathname
        stack = [value]
        while stack:
            v = stack.pop()
            if isinstance(v, dict):
                stack.extend(v.values())
            elif isinstance(v, (list, tuple)):
                stack.extend(v)
            elif isinstance(v, (str, Path)) and 0 < len(str(v)) < 4096 and '\n' not in str(v):
                text = str(v)
                if text.lower().startswith('file:'):
                    path = unquote(urlparse(text).path)
                    if not host.WINDOWS:                    # extra slashes name the same file, not another computer
                        path = '/' + path.lstrip('/')
                    text = url2pathname(path)
                if not os.path.isabs(text):
                    continue
                given = Path(text).expanduser().absolute()
                try:
                    resolved = given.resolve()
                except (OSError, RuntimeError):
                    resolved = given
                if self._in_store(given) or self._in_store(resolved):
                    if not (self._saved_claude_result(given, False) or self._saved_claude_result(resolved, False)):
                        return str(v)
        return None

    def picture_bytes(self, path):
        """Deliver one file-backed Image issued by an editing tool. The source earns no lasting read grant."""
        source = _literal(path, self.cwd)
        if source.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
            raise ValueError(DENIED)
        if source.is_symlink() or self._in_store(source) or self._in_store(source.resolve()):
            raise ValueError(DENIED)
        issued = StageFiles(self.cwd, files=(source.resolve(),), private=self.private, _pinned=True)
        with issued.path(source).open('rb') as stream:
            if not os.path.samestat(os.fstat(stream.fileno()), issued.path(source).stat()):
                raise ValueError(DENIED)
            return stream.read()

    def register(self, server):
        """Two stage-only tools, including when the provider's native sandbox cannot run a command."""
        from mcp.server.mcpserver import Image

        work = self.artifacts[0] if self.artifacts else self.cwd

        def start(path):
            """Where a relative path starts: a code file in this session's scratch folder, anything else in the
            project's stage artifacts (stage_read finds what stage_write saved under the same name)."""
            code = self.scratch is not None and Path(str(path)).suffix.lower() in CODE_TEXT
            return _literal(path, self.scratch if code else work)

        def letitedit_stage_read(path: str = '.', offset: int = 0, limit: int = 65536):
            """Read text by character offset, open an image, or list a folder. Relative paths start in the project's
            stage artifacts; a code file (.js, .html, .css, .py, .svg and the like) in this session's scratch folder."""
            value = start(path)
            bounded = os.environ.get('LETITEDIT_TOOL_PROFILE', '').startswith('antigravity-')
            if bounded and (offset < 0 or not 1 <= limit <= 262144):
                raise ValueError('Use a nonnegative character offset and a limit of 1 to 262144.')

            def page(text):
                from letitedit.app import antigravity_reading
                return antigravity_reading.file_page(path, text, offset, limit)

            try:
                folder = self.path(value, directory=True)
            except ValueError:
                folder = None
            if folder is not None:
                names = []
                for child in folder.iterdir():
                    for directory in (False, True):
                        try:
                            self.path(child, directory=directory)
                        except ValueError:
                            continue
                        names.append(child.name)
                        break
                text = '\n'.join(sorted(names))
                return page(text[offset:offset + limit + 1]) if bounded else text
            target = self.path(value)
            if offset < 0 or not 1 <= limit <= 262144:
                raise ValueError('Use a nonnegative character offset and a limit of 1 to 262144.')
            with target.open('rb') as opened:
                # Recheck the file we actually opened before returning any bytes.
                if not os.path.samestat(os.fstat(opened.fileno()), self.path(value).stat()):
                    raise ValueError(DENIED)
                fmt = target.suffix[1:].lower()
                if fmt in ('png', 'jpg', 'jpeg', 'webp', 'gif'):
                    if os.fstat(opened.fileno()).st_size > 32 * 1024 * 1024:
                        raise ValueError('Use letitedit_look for a preview of this large image.')
                    return Image(data=opened.read(), format='jpeg' if fmt == 'jpg' else fmt)
                with io.TextIOWrapper(opened, encoding='utf-8-sig') as stream:
                    left = offset
                    while left:
                        consumed = stream.read(min(left, 65536))
                        if not consumed:
                            return ''
                        left -= len(consumed)
                    return page(stream.read(limit + 1)) if bounded else stream.read(limit)

        def letitedit_stage_write(path: str, text: str) -> str:
            """Save a text artifact. Relative paths start in the project's stage artifacts; code for a code tool
            (.js, .html, .css, .py, .svg and the like) is saved in this session's own scratch folder."""
            value = start(path)
            target = self.path(value, write=True)
            if target in (work / 'brief.json', work.parent / 'brief.json'):
                from letitedit.timeline import asks
                if not asks.studio(work):
                    # The parent may be shared. Read only granted paths and keep decisions in this cut.
                    side = self.path(work / 'brief.json', write=True)
                    shared = work.parent / 'brief.json'
                    if shared in self.writable_files:
                        self.path(shared, write=True)
                    previous = asks.saved(work, parent=shared in self.writable_files)
                    replacement = json.loads(text.lstrip('\ufeff'))
                    if not isinstance(replacement, dict):
                        raise ValueError('brief.json needs a JSON object.')
                    asks.check_rewrite(previous, replacement)
                    # An initial, undecided parent list can seed multiple deliverables.
                    if 'asks' in previous or any(row.get('status') != 'open' for row in asks.parse(replacement)):
                        value = target = side
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = tempfile.NamedTemporaryFile(dir=target.parent, mode='w', encoding='utf-8', delete=False)
            tmp = Path(temp.name)
            try:
                with temp:
                    temp.write(text)
                tmp.replace(self.path(value, write=True))
            finally:
                tmp.unlink(missing_ok=True)
            return str(target)

        server.add_tool(letitedit_stage_read)
        server.add_tool(letitedit_stage_write)
