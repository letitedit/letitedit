"""Where letitedit's files are: one answer for every module, whatever folder the module sits in.

Two roots, because the tools have always used both and they differ only when LETITEDIT_ROOT is set (a sandbox
install, a test):

    install_root()   LETITEDIT_ROOT, else the folder above bridge\\ (a str, normalised). Read each call, so a
                     module that reads it while it is imported sees the environment as it is then, as before.
    CODE_ROOT        the folder above bridge\\, resolved: where this copy of the code is, whatever LETITEDIT_ROOT says.
    BRIDGE           CODE_ROOT \\ bridge (the tool server's own files: data files, workers, entry scripts).
    ROOT_TEXT        the folder above bridge\\ as dirname(dirname(abspath(__file__))) gave it from a module in
                     bridge\\ (a str: not normalised, LETITEDIT_ROOT not read).
    BRIDGE_TEXT      bridge\\ the same way, as dirname(abspath(__file__)) gave it from a module in bridge\\.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile

# bridge\letitedit\core\paths.py: four folders up is the install folder, as dirname(dirname(abspath(__file__))) was
# from a module in bridge\ (abspath, not resolve: the same text the old one-liner gave, junctions and all)
_HERE = os.path.abspath(__file__)
ROOT_TEXT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_HERE))))
BRIDGE_TEXT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
_ROOT_TEXT = ROOT_TEXT

CODE_ROOT = Path(__file__).resolve().parents[3]
if os.name != 'nt' and (CODE_ROOT / '.prefix').is_symlink():
    CODE_ROOT = (CODE_ROOT / '.prefix').resolve()
    ROOT_TEXT = _ROOT_TEXT = str(CODE_ROOT)
    BRIDGE_TEXT = str(CODE_ROOT / 'bridge')
BRIDGE = CODE_ROOT / 'bridge'


def install_root():
    """LETITEDIT_ROOT, else the folder above bridge\\: os.path.normpath of it, as a str."""
    return os.path.normpath(os.environ.get('LETITEDIT_ROOT') or _ROOT_TEXT)


_KEYS = {}


def media_content_key(path):
    st = os.stat(path)
    memo = (str(Path(path).resolve()), st.st_size, st.st_mtime_ns)
    if memo not in _KEYS:
        h = hashlib.sha1()
        with open(path, 'rb') as fh:
            h.update(fh.read(2 * 1024 * 1024))
        _KEYS[memo] = f'{st.st_size}-{h.hexdigest()[:16]}'
    return _KEYS[memo]


def stage_grant_name(path, suffix):
    return hashlib.sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest() + suffix


def record_stage_output(path, *, folder=False, listing=False, ledger=None):
    """A tool minted this output for its caller. Only stage servers keep grants, outside the model's writable area."""
    ledger = ledger or os.environ.get('LETITEDIT_STAGE_OUTPUT_GRANTS')
    if ledger:
        try:
            supplied = Path(path)
            target = supplied.resolve()
            if not supplied.is_symlink() and (target.is_dir() if folder or listing else target.is_file()):
                suffix = '.listing' if listing else '.folder' if folder else '.file'
                entry = Path(ledger) / stage_grant_name(target, suffix)
                with entry.open('x', encoding='utf-8') as stream:
                    json.dump(str(target), stream)
        except (OSError, RuntimeError):
            pass  # Already recorded, or the grant could not be saved. The tool's own result still stands.
    return path


def record_stage_outputs(*made):
    """Receipts for what a render produced or reused from its verified cache: each existing file, or a folder of
    frames as a folder. Nothing outside an unattended stage."""
    if os.environ.get('LETITEDIT_STAGE_OUTPUT_GRANTS'):
        for path in made:
            if path:
                record_stage_output(path, folder=Path(path).is_dir())
    return made


def create_tool_output_folder(path):
    """An unattended tool gets its own empty output directory, even when two calls choose the same name."""
    if not os.environ.get('LETITEDIT_STAGE_OUTPUT_GRANTS'):
        path.mkdir(parents=True, exist_ok=True)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    own = Path(tempfile.mkdtemp(prefix=path.name + '-', dir=path.parent))
    return record_stage_output(own, folder=True)
