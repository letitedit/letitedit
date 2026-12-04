"""Music generation worker for music_gen.py (runs in C:\\LetItEdit\\envs\\music_acestep, not the bridge's Python).

ACE-Step 1.5 (ACE Studio + StepFun, MIT; code at a fixed commit in models\\ace-step-1.5-code, weights in
models\\ace-step-1.5: the 2B 'turbo' DiT, the VAE and Qwen3-Embedding-0.6B as text encoder). The 5 Hz planning LM is
not installed: text2music runs DiT-only from the caption and the metadata given (bpm, key, time signature, length).
Nothing is downloaded at run time (HF_HUB_OFFLINE=1; the LM presence check is answered locally).

Protocol: one JSON request per stdin line, one JSON reply per stdout line, matched by "id".
    {"id": 1, "op": "generate", "caption": "...", "duration": 30, "bpm": 110 | null, "key": "C major" | "",
     "time_signature": "4" | "", "seed": 7, "steps": 8, "shift": 3.0, "out": "...wav", "way": "card"}
    {"id": 2, "op": "release"}   model unloaded (GPU and RAM)
    {"id": 3, "op": "memory"}
The first line written is {"ready": true, ...}. Exits on EOF or after IDLE seconds idle (IN_RAM_IDLE with models in RAM).

way: where the models are while a track is made, from the fastest to the one that needs the least graphics memory
    card     every model stays on the card
    models   the text encoder and the sound decoder go to the card only for their step; the music model (4.5 GB) stays
    parts    the music model too, in two halves one after the other (what reads the description, then what writes the
             music), so nothing stays on the card between tracks
A track that runs out of graphics memory is made again the next way down ("note" in the reply says so). Without a
graphics card there is nothing to move: "card". The older "offload": true means "models".
"""
_SAI_ROOT = __import__('os').path.normpath(__import__('os').environ.get('LETITEDIT_ROOT') or __import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))   # install root: LETITEDIT_ROOT, else the folder above bridge
import glob
import json
import os
import shutil
import sys
import tempfile
import threading
import time

IDLE = float(sys.argv[1]) if len(sys.argv) > 1 else 600.0
OUT = sys.stdout
sys.stdout = sys.stderr

MODELS = os.environ.get('LETITEDIT_MODELS_HOME', os.path.join(_SAI_ROOT, 'models'))
CKPT = os.environ.get('LETITEDIT_ACESTEP_DIR', os.path.join(MODELS, 'ace-step-1.5'))
CODE = os.environ.get('LETITEDIT_ACESTEP_CODE') or (
    sorted(glob.glob(os.path.join(MODELS, 'ace-step-1.5-code', 'ACE-Step-1.5-*', '')))[:1] or [''])[0]
CONFIG = 'acestep-v15-turbo'
NEEDED = ['vae', 'Qwen3-Embedding-0.6B', CONFIG]
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['ACESTEP_CHECKPOINTS_DIR'] = CKPT
S = {'h': None, 'device': 'cpu', 'way': None}
WAYS = ('card', 'models', 'parts')
IN_RAM_IDLE = 120.0             # with models waiting in RAM (5-12 GB of it) the process ends this soon when idle


def send(obj):
    OUT.write(json.dumps(obj) + '\n')
    OUT.flush()


def _handler(way):
    if S['h'] is not None and S['way'] == way:
        return S['h'], 0.0
    t = time.time()
    if CODE not in sys.path:
        sys.path.insert(0, CODE)
    import acestep.model_downloader as md
    import acestep.core.generation.handler.init_service_downloads as isd

    def present(d=None):
        return all((md.get_checkpoints_dir() / c).exists() for c in NEEDED)
    md.check_main_model_exists = present
    isd.check_main_model_exists = present
    from acestep.handler import AceStepHandler
    S['h'] = None
    _free()
    h = AceStepHandler()
    status, ok = h.initialize_service(project_root=CODE, config_path=CONFIG, device=S['device'],
                                      offload_to_cpu=way != 'card', offload_dit_to_cpu=way == 'parts')
    if not ok:
        raise RuntimeError(f'ACE-Step did not start: {status}')
    if way == 'parts':
        _in_parts(h, _free)
    S['h'], S['way'] = h, way
    return h, time.time() - t


def _in_parts(h, freed):
    """The music model on the card one half at a time, in place of ACE-Step's own move of the whole of it. A half comes
    up from RAM when it is first called and leaves as its memory is given back: the weights never change, so nothing is
    copied down. freed() gives the memory of a half that left back to the card."""
    import contextlib
    model, held = h.model, [None]
    halves = [[getattr(model, n) for n in ('encoder', 'tokenizer', 'detokenizer') if getattr(model, n, None) is not None],
              [model.decoder]]
    kept = [[(t, t.data) for part in half for t in list(part.parameters()) + list(part.buffers())] for half in halves]

    def hold(n):
        if held[0] == n:
            return
        if held[0] is not None:
            for t, in_ram in kept[held[0]]:
                t.data = in_ram
            held[0] = None
            freed()
        if n is not None:
            held[0] = n                        # before the move: one that fails half way is put back too
            for t, in_ram in kept[n]:
                t.data = in_ram.to(h.device)

    for n, half in enumerate(halves):
        for part in half:
            part.register_forward_pre_hook(lambda module, args, n=n: hold(n))
    whole = h._load_model_context

    @contextlib.contextmanager
    def context(name):
        if name != 'model':
            with whole(name):
                yield
            return
        h.silence_latent = h.silence_latent.to(h.device).to(h.dtype)
        try:
            yield
        finally:
            hold(None)
    h._load_model_context = context


def _free():
    import gc
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _generate(req, way):
    import torch
    h, load_s = _handler(way)
    from acestep.inference import GenerationParams, GenerationConfig, generate_music
    seed = int(req['seed'])
    p = GenerationParams(task_type='text2music', caption=req['caption'], lyrics='[Instrumental]', instrumental=True,
                         duration=float(req['duration']), bpm=int(round(req['bpm'])) if req.get('bpm') else None,
                         keyscale=req.get('key') or '', timesignature=str(req.get('time_signature') or ''),
                         inference_steps=int(req.get('steps', 8)), shift=float(req.get('shift', 3.0)), seed=seed,
                         thinking=False, use_cot_metas=False, use_cot_caption=False, use_cot_language=False,
                         enable_normalization=True, normalization_db=float(req.get('peak_db', -1.0)))
    c = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[seed], audio_format='wav')
    tmp = tempfile.mkdtemp(prefix='acestep_')
    if S['device'] == 'cuda':
        torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    try:
        r = generate_music(h, None, p, c, save_dir=tmp)
        if not r.success or not r.audios:
            raise RuntimeError(f'ACE-Step: {r.error or r.status_message}')
        os.makedirs(os.path.dirname(os.path.abspath(req['out'])), exist_ok=True)
        shutil.move(r.audios[0]['path'], req['out'])
        sr = int(r.audios[0]['sample_rate'])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    peak = torch.cuda.max_memory_allocated() / 2**20 if S['device'] == 'cuda' else 0
    reserved = torch.cuda.max_memory_reserved() / 2**20 if S['device'] == 'cuda' else 0
    return {'file': req['out'], 'sample_rate': sr, 'seed': seed, 'load_s': round(load_s, 2),
            'run_s': round(time.time() - t0, 2), 'gpu_peak_mb': round(peak), 'gpu_reserved_mb': round(reserved),
            'way': way, 'offload_to_cpu': way != 'card',
            'dtype': str(getattr(h, 'dtype', '')).replace('torch.', '')}


def _short_of_memory(e):
    text = str(e).lower()
    return 'out of memory' in text or 'insufficient free vram' in text


def op_generate(req):
    way = req.get('way') or ('models' if req.get('offload') else 'card')
    if way not in WAYS:
        raise ValueError(f"way: {', '.join(WAYS)}")
    if S['device'] != 'cuda':
        way = 'card'
    tried = []
    while True:
        try:
            reply = _generate(req, way)
            break
        except Exception as e:  # noqa: BLE001
            down = WAYS[WAYS.index(way) + 1:]
            if S['device'] != 'cuda' or not down or not _short_of_memory(e):
                raise
            tried.append(way)
            way = down[0]
        S['h'] = None                          # outside the except: the error's frames hold tensors
        _free()
    if tried:
        reply['note'] = f"ran out of GPU memory ({', '.join(tried)}); made again with {way}"
    return reply


def op_release(req):
    S['h'] = None
    S['way'] = None
    _free()
    return {'released': True}


def op_memory(req):
    import torch
    if S['device'] != 'cuda':
        return {'allocated_mb': 0, 'reserved_mb': 0}
    free, total = torch.cuda.mem_get_info()
    return {'allocated_mb': round(torch.cuda.memory_allocated() / 2**20),
            'reserved_mb': round(torch.cuda.memory_reserved() / 2**20), 'free_mb': round(free / 2**20),
            'total_mb': round(total / 2**20), 'loaded': ['ace-step-1.5'] if S['h'] is not None else []}


def idle_s():
    return min(IDLE, IN_RAM_IDLE) if S['way'] in ('models', 'parts') else IDLE


OPS = {'generate': op_generate, 'release': op_release, 'memory': op_memory, 'ping': lambda req: {'pong': True}}


def main():
    import torch
    S['device'] = 'cuda' if torch.cuda.is_available() else 'cpu'
    send({'ready': True, 'device': S['device'], 'torch': torch.__version__, 'pid': os.getpid(), 'code': CODE,
          'checkpoints': CKPT, 'gpu': torch.cuda.get_device_name(0) if S['device'] == 'cuda' else None})
    last = [time.time()]
    busy = [False]

    def watchdog():
        while True:
            time.sleep(15)
            if not busy[0] and time.time() - last[0] > idle_s():
                os._exit(0)
    threading.Thread(target=watchdog, daemon=True).start()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        busy[0] = True
        req = {}
        try:
            req = json.loads(line)
            if req.get('op') == 'quit':
                send({'id': req.get('id'), 'bye': True})
                break
            reply = OPS[req['op']](req)
            reply['id'] = req.get('id')
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            reply = {'id': req.get('id'), 'error': f'{type(e).__name__}: {e}', 'oom': _short_of_memory(e)}
        reply['on_gpu'] = S['h'] is not None and S['device'] == 'cuda' and S['way'] != 'parts'
        send(reply)
        last[0] = time.time()
        busy[0] = False


if __name__ == '__main__':
    main()
