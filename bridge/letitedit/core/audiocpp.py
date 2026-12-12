r"""audio.cpp: one native runtime (C++ on ggml, Apache-2.0) for the local sound models that run without Python.

ACE-Step 1.5 with its planner is the first (music_native.py); YuE 2 and HTDemucs stems are meant to use the same
engine, download, gate and runner (#68). Nothing here knows about one model beyond the PACKAGES table.

    PACKAGES                     {name: {'manifest': model_fetch id, 'family', 'model_dir', 'title', 'profiles': [...]}}
    engine_dir() / cli()         where the pinned engine is unpacked, and its command-line program
    ready(name)                  the engine and the package's files are on this PC (reads files only, takes no lock)
    ensure(name, feature)        first use: downloads what is missing (first_use / model_fetch: sizes, SHA-256, the
                                 'model_downloads' setting), then the engine's folder
    estimate(name, seconds, free_gb=None) -> {'peak_gb', 'commit_gb', 'minutes', 'backend', 'threads', 'measured_on',
                                 'profile', 'options'}: from what was measured, scaled to this PC's threads; minutes
                                 None where nothing was measured. The profile: the fastest whose memory fits in free_gb
                                 beside HEADROOM_GB, else the leanest
    gate(name, seconds, what)    before a run: makes room (memory_room) and returns the estimate with 'warning' (a speed
                                 note to pass on, never a refusal) or raises NotEnoughMemory when the PC's free memory
                                 is under the run's peak plus FREE_MARGIN_GB (it would page to disk and stall the editor)
    cpu_unfit(features, backend_name='cpu') -> None, or the plain reason this PC's processor can't run the pinned engine
                                 at the speed it was measured at (host.cpu_features(); hardware._music_native falls
                                 back on it, #179)
    run(name, args, timeout, log=None, options=None) -> {'returncode', 'seconds', 'peak_ram_gb', 'peak_commit_gb', 'stdout_tail'}
                                 the engine as its own process, below normal priority, with no console window and no
                                 network use (the command-line program has no network code; nothing it reads comes from
                                 outside the pinned files); RunFailed on a non-zero exit, with the log's tail

The engine is a separate Apache-2.0 program run as its own process beside the GPL-3 editor: an aggregate. It reads
only hash-pinned files (model_fetch checks every byte before it is placed).
Settings (settings.json, hardware.DEFAULTS): 'audiocpp_backend' ('cpu', the only one measured so far; 'vulkan',
'cuda', 'metal' need that engine build), 'audiocpp_threads' (0 = this PC's logical processors less one).
"""
from __future__ import annotations
import letitedit.core.quiet_subprocess as quiet_subprocess  # noqa: F401  (T52: no console windows)

import os
import subprocess
import threading
import time
from pathlib import Path

ENGINE = 'audiocpp-engine'                  # model_fetch id of the engine archive for this system
VERSION = 'v0.9.7'                          # pinned release: https://github.com/0xShug0/audio.cpp/releases/tag/v0.9.7
LICENCE = 'Apache-2.0 (https://github.com/0xShug0/audio.cpp/blob/v0.9.7/LICENSE)'
FREE_MARGIN_GB = 1.0                        # free memory kept beyond a run's measured peak
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
BELOW_NORMAL = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)

HEADROOM_GB = 4.0                           # what the rest of the PC (Windows, the editor, the AI) keeps beside a run
#                                             before a faster profile that needs more memory is chosen

# profiles: ways to run a package, the one that needs least memory first, each with the engine's options and what was
# measured per backend on the machine named: peak_gb, the process's peak working set; commit_gb, its peak committed
# (private) memory; s_per_30s, wall time for 30 s of output with `threads` threads, loading and the planner included;
# fixed_s, the part that doesn't grow with the length; on a graphics card vram_gb, the card's memory it takes (no
# thread scaling there). A backend not measured is never guessed (minutes: None).
AZURE_D4S = 'Azure D4s_v5, Xeon Platinum 8573C 2 cores / 4 threads, 16 GB, no graphics card (measured 5 Dec 2026)'
RTX_2070S = 'NVIDIA GeForce RTX 2070 SUPER 8 GB, Ryzen 7 3700X (measured 5 Dec 2026)'
CARD_MARGIN_GB = 0.5                        # card memory kept free beyond a run's measured use
PACKAGES = {
    'ace-step-turbo': {
        'manifest': 'audiocpp-ace-step-1.5-turbo-q8', 'family': 'ace_step',
        'model_dir': '.', 'title': 'ACE-Step 1.5 turbo with its 1.7B planner (Q8_0)',
        'licence': 'MIT (ACE-Step 1.5 weights and code); Qwen3-Embedding-0.6B inside: Apache-2.0',
        'profiles': [
            # graphs and caches let go after each stage: 5.9 GB of weights stay, 8.4 GB committed at the most
            {'name': 'lean', 'options': ['--session-option', 'ace_step.mem_saver=true'],
             'measured': {'cpu': {'peak_gb': 7.7, 'commit_gb': 8.4, 's_per_30s': 344.0, 'fixed_s': 45.0, 'threads': 4,
                                  'on': AZURE_D4S},
                          # engine start and model load are most of it: the music is about 4 s per 30 s
                          'cuda': {'peak_gb': 2.7, 'commit_gb': 9.3, 's_per_30s': 19.2, 'fixed_s': 16.5, 'threads': 1,
                                   'vram_gb': 7.4, 'on': RTX_2070S},
                          # its first run on a PC builds its shaders: about 40 s more, once
                          'vulkan': {'peak_gb': 5.5, 'commit_gb': 11.8, 's_per_30s': 18.5, 'fixed_s': 12.8,
                                     'threads': 1, 'vram_gb': 7.4, 'on': RTX_2070S}}},
            # the sound decoder in 1024-frame tiles: 2.6x faster at that step, 3.4 GB more
            {'name': 'fast', 'options': ['--session-option', 'ace_step.mem_saver=true',
                                         '--session-option', 'ace_step.vae_tile_frames=1024',
                                         '--session-option', 'ace_step.vae_tile_overlap_frames=64'],
             'measured': {'cpu': {'peak_gb': 11.0, 'commit_gb': 11.8, 's_per_30s': 228.0, 'fixed_s': 45.0,
                                  'threads': 4, 'on': AZURE_D4S}}},
        ],
    },
}


# What the pinned engine needs of the processor (#179). The release's '-cpu-portable' builds (Windows and Linux) carry
# a ggml CPU library per processor generation, from plain x86-64 to AVX-512, and load the best one this processor runs
# at start-up; the plain '-cpu' builds were compiled for AVX-512 and died at start (illegal instruction) on processors
# without it. Every time measured here used AVX2 or better: without AVX2 a take would take many times longer.
# Windows on Arm runs the x64 program by emulation (not measured); macOS gets the Apple-silicon Metal build.
ENGINE_ARCH = {'windows': ('x86_64', 'arm64'), 'linux': ('x86_64',), 'macos': ('arm64',)}
ILLEGAL_INSTRUCTION = (-4, 132, 0xC000001D, -0x3FFFFFE3)   # SIGILL; a shell's 128 + 4; Windows' STATUS_ILLEGAL_INSTRUCTION


def cpu_unfit(features, backend_name='cpu'):
    """None when this PC's processor can run the pinned engine at the speed it was measured at, else the plain reason
    music isn't made on it. features: host.cpu_features(); what isn't known (None) never stops it."""
    import letitedit.core.host as host
    f = features or {}
    arch, ok = f.get('arch'), ENGINE_ARCH.get(host.system_name())
    if arch and ok and arch not in ok:
        kind = 'Apple-silicon' if ok == ('arm64',) else 'x86-64 (Intel or AMD)'
        return f"the music engine is built for {kind} processors and this PC's is {arch}, so music is not made on it"
    if backend_name == 'cpu' and f.get('avx2') is False:
        return ("this PC's processor has no AVX2 (most made before about 2015 lack it): the music engine would take "
                'many times longer than the minutes it was measured at, so music is not made on it')
    return None


class NotEnoughMemory(RuntimeError):
    pass


class RunFailed(RuntimeError):
    pass


def _root():
    import letitedit.core.model_fetch as model_fetch
    return model_fetch


def engine_dir():
    mf = _root()
    return mf.dest_dir(mf.entry(ENGINE))


def cli():
    return engine_dir() / ('audiocpp_cli.exe' if os.name == 'nt' else 'audiocpp_cli')


def model_path(name):
    mf = _root()
    p = PACKAGES[name]
    return mf.dest_dir(mf.entry(p['manifest'])) / p['model_dir']


def scratch():
    """The engine's temporary folder: 'audiocpp' in letitedit's cache (LETITEDIT_CACHE, else the install's cache)."""
    d = Path(os.environ.get('LETITEDIT_CACHE') or _root().ROOT / 'cache') / 'audiocpp'
    d.mkdir(parents=True, exist_ok=True)
    return d


def ready(name):
    """The engine and the package's files are here: their sizes match the manifest (no hashing, no lock)."""
    try:
        mf = _root()
        return all(not mf.status(i)['missing_bytes'] for i in (ENGINE, PACKAGES[name]['manifest'])) and cli().is_file()
    except Exception:  # noqa: BLE001 - no manifest or no entry: not here
        return False


def ensure(name, feature=''):
    """What the package needs, downloaded on first use under the 'model_downloads' setting (ModelMissing otherwise)."""
    import letitedit.core.first_use as first_use
    first_use.need(models=[ENGINE, PACKAGES[name]['manifest']], feature=feature)
    if not cli().is_file():
        raise RunFailed(f'the audio.cpp engine was downloaded but {cli().name} is not in {engine_dir()}')
    if os.name != 'nt':
        try:
            cli().chmod(cli().stat().st_mode | 0o111)
        except OSError:
            pass
    return model_path(name)


def _settings():
    try:
        import letitedit.core.hardware as hardware
        return hardware.settings(create=False)
    except Exception:  # noqa: BLE001
        return {}


def backend():
    return str(_settings().get('audiocpp_backend') or 'cpu').lower()


def threads():
    n = int(_settings().get('audiocpp_threads') or 0)
    return n if n > 0 else max(1, os.cpu_count() or 2)   # all of them, as measured; the run itself is below normal


def estimate(name, seconds=30.0, free_gb=None):
    """What a run of `seconds` of output is expected to need, from the measured table (None where unmeasured), with
    the profile it would run in: the fastest whose peak fits in free_gb beside HEADROOM_GB, else the leanest."""
    b, n = backend(), threads()
    profiles = PACKAGES[name]['profiles']
    out = {'backend': b, 'threads': n, 'peak_gb': None, 'commit_gb': None, 'minutes': None, 'measured_on': None,
           'profile': profiles[0]['name'], 'options': list(profiles[0]['options'])}
    measured = [p for p in profiles if p['measured'].get(b)]
    if not measured:
        return out
    pick = measured[0]
    for p in measured[1:]:
        if free_gb is not None and free_gb >= p['measured'][b]['commit_gb'] + FREE_MARGIN_GB + HEADROOM_GB:
            pick = p
    m = pick['measured'][b]
    # the length-dependent part scales with the length and, on the processor, roughly inversely with the threads
    per = (m['s_per_30s'] - m['fixed_s']) * max(seconds, 1.0) / 30.0
    total = (m['fixed_s'] + per) * m['threads'] / n if b == 'cpu' and n < m['threads'] else m['fixed_s'] + per
    return {**out, 'peak_gb': m['peak_gb'], 'commit_gb': m['commit_gb'], 'minutes': round(total / 60.0, 1),
            'vram_gb': m.get('vram_gb'), 'measured_on': m['on'], 'profile': pick['name'],
            'options': list(pick['options'])}


def card_free_gb():
    """The graphics card's free memory now (the most free of this PC's NVIDIA cards), in GB; None where it can't be
    read (no NVIDIA card or driver tool: other cards aren't checked)."""
    import letitedit.core.hardware as hardware
    cards = hardware._nvidia_smi()
    return max(c['free_mb'] for c in cards) / 1024.0 if cards else None


def gate(name, seconds, what):
    """Before a run: room made for it, then a hard stop only when the free memory is under its peak plus the margin."""
    import letitedit.core.memory_room as memory_room
    est = estimate(name, seconds)                       # the leanest: what room is made for
    need = (est['commit_gb'] or est['peak_gb'] or 0) + FREE_MARGIN_GB
    if need > FREE_MARGIN_GB:
        try:
            memory_room.make_room(need, what)
        except Exception:  # noqa: BLE001 - making room never refuses; the reading below decides
            pass
    free, commit_free = memory_room.memory_gb()
    room = None if free is None else min(free, commit_free if commit_free is not None else free)
    est = estimate(name, seconds, free_gb=room)         # a faster profile only with plenty to spare
    est['free_gb'] = None if free is None else round(free, 1)
    if est['peak_gb'] and free is not None and free < est['peak_gb'] + FREE_MARGIN_GB:
        raise NotEnoughMemory(
            f"{what} needs about {est['peak_gb']:g} GB of the PC's memory (RAM) and only {free:.1f} GB is free now: "
            'it would slow the whole PC to a crawl. Close other programs and ask again, or use a library song or a '
            'written score, which need far less.')
    if commit_free is not None and est['commit_gb'] and commit_free < est['commit_gb'] + FREE_MARGIN_GB:
        raise NotEnoughMemory(
            f"{what} needs about {est['commit_gb']:g} GB of memory the PC can promise and only {commit_free:.1f} GB is "
            'left: other programs hold the rest. Close some and ask again, or use a library song or a written score.')
    if est['backend'] != 'cpu' and est.get('vram_gb'):
        card = card_free_gb()
        est['card_free_gb'] = None if card is None else round(card, 1)
        if card is not None and card < est['vram_gb'] + CARD_MARGIN_GB:
            # it still runs, the sound decoder spilling out of the card: measured 40 s for a step that takes 2.6 s
            est['warning'] = (f'the graphics card has {card:.1f} GB free and this needs about {est["vram_gb"]:g} GB: '
                              'other programs hold the rest, so the music can take several times longer; closing '
                              'them gives it back')
    if est['minutes'] is not None and est['backend'] == 'cpu' and est['minutes'] >= 1.0:
        est['warning'] = (f"made on this PC's processor: about {est['minutes']:g} minutes for {seconds:.0f} s of music; "
                          'the PC stays usable meanwhile')
    return est


def _peak_windows(proc):
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                                           'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                                           'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
    c = PMC()
    c.cb = ctypes.sizeof(c)
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    if not k32.K32GetProcessMemoryInfo(wintypes.HANDLE(int(proc._handle)), ctypes.byref(c), c.cb):
        return None, None
    return c.PeakWorkingSetSize / 2**30, c.PeakPagefileUsage / 2**30


class _PosixPeak(threading.Thread):
    """The child's peak resident memory (VmHWM) while it runs, read from /proc (Linux; elsewhere None)."""

    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.peak, self.stop = pid, None, threading.Event()

    def run(self):
        path = f'/proc/{self.pid}/status'
        while not self.stop.wait(0.5):
            try:
                for line in open(path, encoding='ascii', errors='replace'):
                    if line.startswith('VmHWM:'):
                        self.peak = int(line.split()[1]) / 2**20
            except OSError:
                return


def run(name, args, timeout=3600, log=None, options=None):
    """The engine on the package: `--family`, `--model`, `--backend`, `--threads` from the package and the settings,
    the profile's options (default: the leanest), then args. Returns the measured run; raises RunFailed (with the
    log's tail) on a non-zero exit or a timeout."""
    p = PACKAGES[name]
    opts = p['profiles'][0]['options'] if options is None else options
    cmd = [str(cli()), '--family', p['family'], '--model', str(model_path(name)), '--backend', backend(),
           '--threads', str(threads()), *[str(a) for a in opts], *[str(a) for a in args]]
    log_path = Path(log) if log else None
    t0 = time.monotonic()
    kw = {'creationflags': NO_WINDOW | BELOW_NORMAL} if os.name == 'nt' else {}
    # the engine unpacks a model's small settings files into its temporary folder: letitedit's cache, not the system's
    tmp = scratch()
    env = {**os.environ, 'HF_HUB_OFFLINE': '1', 'TMP': str(tmp), 'TEMP': str(tmp), 'TMPDIR': str(tmp)}
    out = open(log_path, 'w', encoding='utf-8', errors='replace') if log_path else subprocess.DEVNULL
    try:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                cwd=str(engine_dir()), env=env, **kw)
        if os.name != 'nt':
            try:   # set from here, not in the child: the server has threads, so no preexec_fn
                os.setpriority(os.PRIO_PROCESS, proc.pid, 10)
            except (OSError, AttributeError):
                pass
        watch = None if os.name == 'nt' else _PosixPeak(proc.pid)
        if watch:
            watch.start()
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise RunFailed(f'audio.cpp did not finish within {timeout} s') from None
        if os.name == 'nt':
            peak, commit = _peak_windows(proc)
        else:
            watch.stop.set()
            watch.join(2)
            peak, commit = watch.peak, None   # macOS: no /proc, so not measured (None)
    finally:
        if log_path:
            out.close()
    tail = ''
    if log_path and log_path.exists():
        tail = log_path.read_text(encoding='utf-8', errors='replace')[-2000:]
    rep = {'returncode': code, 'seconds': round(time.monotonic() - t0, 2),
           'peak_ram_gb': None if peak is None else round(peak, 2),
           'peak_commit_gb': None if commit is None else round(commit, 2), 'stdout_tail': tail,
           'backend': backend(), 'threads': threads(), 'engine': f'audio.cpp {VERSION}'}
    if code in ILLEGAL_INSTRUCTION:
        raise RunFailed(f"audio.cpp stopped at once (exit code {code}, an instruction this PC's processor doesn't "
                        f'have): this engine build does not run on this processor. {tail[-400:].strip()}')
    if code != 0:
        raise RunFailed(f'audio.cpp stopped with exit code {code}: {tail[-600:].strip()}')
    return rep
