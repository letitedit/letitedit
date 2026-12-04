"""Stage a still drawing, run the CPU worker and publish exactly one validated RGBA frame."""
import copy
import hashlib
import os
from pathlib import Path
import tempfile
import types

from PIL import Image

from letitedit.app.stage_files import ENV, StageFiles
from letitedit.catalogs import fonts
from letitedit.core import os_sandbox


# Reviewed package sources at T458's branch point. A changed template needs a reviewed digest.
_SHIPPED = {
    'asset_sticker.py': '8aa0843b6b689149b4cc5d4c5329096025d70c797517538a69888c5c08cbacdd',
    'badge.py': 'fdc4c7140e88903185aabb35c464dfd1a8d02df410763915ae810bfdfefe102f',
    'big_number.py': 'fa29592148e7d8a7dfede4251af5d8f02a11ce8f120418bc7c5231a22dc52613',
    'callout.py': 'bf7d6f78fd6a65766ac9b6fcb949a83ff82abbfb7c4fce3b7a75909847a57763',
    'caption_bar.py': 'ed49712c5a15f847feb78d11acc4bf6634323df3822183fa2c29f9e0b5916e78',
    'chapter_card.py': '1d8a89e32e61b934f252fce43491b0fc0685ca36bb1dcd273c019d1308aba969',
    'countdown.py': 'a39cc153475169ed2fe68fd2e97931fbd96cfb5e302b46b17c6ae1fb52e70aa8',
    'depth_parallax.py': '1f99a56f40bb9b89513d13e5e149f3c9df9a99d521de51fe71be8719d64b6fa6',
    'end_card.py': 'c3110961f68e6e69b40c25b2d2103f32ae2a3f537fd3d099e7af86f0cee3099d',
    'letterbox.py': 'fd4180cb7554ee6feb1a15e4f124f882f14b8c424e22ef228d729797a1ac3b5a',
    'list_card.py': '3e521861abe6512d86aa4034f8ea78b500e03d293853ca7e6cbbfdf4ddb39fa8',
    'lower_third.py': 'f1bb3b59f878cb0865a7699291674f06888e54d2f6b0b4c9d79cfb32dae7e10b',
    'popup.py': '16dce331e41e6fdd31d5499f8082447ec8c8b9db32781d2347d6b652f4aee841',
    'progress_bar.py': 'd71c58eb76defb7009ea6a415e1a64e3feb36b17a6187c6e763310c510dc5296',
    'text_pop.py': 'f5a510e7b7b4aa2b40fe41d7e1ab06302f17d31f2ffd6191f0eb1cd363eec187',
    'title_card.py': '3b7d261c53bc539399686bc256d69f89a840f7923e548f8c14e9c41474ef1294',
    'word_captions.py': '7d0e98daefe52e540b320c05d5e4a4ba1aab6f73b7b465f5780b8ce333653e50',
}


def shipped_template(path, shipped_dir):
    os_sandbox.require_backend()
    if path.parent != shipped_dir or path.name not in _SHIPPED:
        raise ValueError('sandbox_unavailable: Look templates need a qualified worker')
    data = os_sandbox.snapshot(path.absolute()).replace(b'\r\n', b'\n')
    if hashlib.sha256(data).hexdigest() != _SHIPPED[path.name]:
        raise ValueError('sandbox_unavailable: this graphic template differs from the shipped version')
    module = types.ModuleType(f'letitedit_ai_graphic_{path.stem}')
    module.__file__ = str(path)
    # Execute the bytes whose digest we checked. Reopening path here would race replacement.
    exec(compile(data, str(path), 'exec'), module.__dict__)
    return module


def source_asset(recipe):
    if not recipe.get('source'):
        return None
    if not os.environ.get(ENV):
        raise ValueError('sandbox_unavailable: a graphic source needs a stage file grant')
    policy = StageFiles.load(os.environ[ENV])
    path = policy.path(recipe['source']['clip'])
    if path.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp', '.bmp'):
        raise ValueError('sandbox_unavailable: this graphic profile accepts still source images')
    info = path.stat()
    return ('source' + path.suffix.lower(), os_sandbox.snapshot(
        path, linked_identity=policy.linked_inputs.get(str(path)), expected_identity=(info.st_dev, info.st_ino)))


def _fonts(kit, inputs):
    # Match only published catalogue entries. A family string in a recipe never becomes a host path.
    names = set()
    for spec in kit.get('fonts', {}).values():
        family = spec.get('family') if isinstance(spec, dict) else spec
        if isinstance(family, str):
            names.add(family)
    faces = []
    total = sum(map(len, inputs.values()))
    for family in fonts.catalog():
        if family['family'] not in names or Path(family['family']).name != family['family']:
            continue
        for filename in family['files']:
            if Path(filename).name != filename or Path(filename).suffix.lower() not in ('.ttf', '.otf'):
                continue
            path = fonts.LIB / family['family'] / filename
            if path.is_file():
                name = f'font-{len(inputs)}{path.suffix}'
                inputs[name] = os_sandbox.snapshot(path, limit=os_sandbox.MAX_FILE - total)
                total += len(inputs[name])
                faces.extend(fonts.bundled_faces(inputs[name], '../inputs/' + name))
    return faces


def render(recipe, kit, width, height, fps, out_dir, digest, limit):
    os_sandbox.require_backend()
    if not (width > 0 and height > 0 and width * height * 4 <= os_sandbox.MAX_FILE):
        raise ValueError('sandbox_unavailable: drawing exceeds the still-frame size limit')
    if recipe['params'].get('animated', True):
        raise ValueError('sandbox_unavailable: animated custom graphics need a qualified encoder')
    source = source_asset(recipe)
    inputs = {}
    staged = copy.deepcopy(recipe)
    if source:
        name, pixels = source
        inputs[name] = pixels
        staged['source']['clip'] = '../inputs/' + name
    assets = _fonts(kit, inputs)
    job = {'recipe': staged, 'kit': kit.source, 'kit_values': dict(kit), 'width': width, 'height': height,
           'fps': fps, 'animated': False, 'out': 'pixels', 'raw_frame': True, 'fonts': assets}
    count = width * height * 4
    reply = os_sandbox.run_worker('graphic', job, inputs=inputs, output='pixels', timeout=limit, file_limit=count)
    if len(reply['output']) != count:
        raise ValueError('invalid_output: the graphic worker returned an incomplete frame')
    # Only the host encodes the PNG. No worker-named path or worker-supplied codec reaches the publisher.
    image = Image.frombytes('RGBA', (width, height), reply['output'])
    frame_hash = hashlib.sha256(reply['output']).hexdigest()[:16]
    path = out_dir / f'custom-isolated-{digest}-{frame_hash}.png'
    with tempfile.NamedTemporaryFile(dir=out_dir, suffix='.png', delete=False) as f:
        tmp = Path(f.name)
    try:
        image.save(tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return {'path': str(path), 'recipe': recipe, 'animated': False, 'frames': 1, 'cached': False}
