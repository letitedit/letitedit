"""Recognise baked graphics that have come back onto the timeline as plain media clips."""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from letitedit.core import media

STILLS = ('.png', '.webp', '.tif', '.tiff')


def video_stream(path):
    info = media.probe(str(path))
    for stream in info['streams']:
        if stream.get('codec_type') == 'video':
            return stream
    raise ValueError(f'No video stream in {Path(path).name}')


def motion_spec(path):
    sidecar = Path(str(path) + '.json')
    if not sidecar.is_file():
        return None
    try:
        data = json.loads(sidecar.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('generated') is not True:
        return None
    spec = data.get('spec')
    if data.get('kind') == 'motion' and isinstance(spec, dict) and spec.get('block'):
        return spec
    return None


def static_caption(item, script, source):
    """Read a declared still's literal text and the actual timeline resource, never execute custom code."""
    from letitedit.timeline import edit_script, timeline_model

    recipe = item['graphic']
    if recipe.get('template') != 'custom' or recipe['params'].get('animated', True):
        raise ValueError('No static caption drawing')
    tree = ast.parse(recipe['code'])
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == 'text']
    if len(calls) != 1 or len(calls[0].args) != 4:
        raise ValueError('Expected a single line of literal caption text')
    call = calls[0]
    text, font_ref, size = map(ast.literal_eval, call.args[1:])
    options = {keyword.arg: ast.literal_eval(keyword.value) for keyword in call.keywords}
    if options.get('anchor') != 'mm' or set(options) - {'anchor', 'fill'} or '\n' in text:
        raise ValueError('Unsupported static text layout')
    horizontal, vertical = call.args[0].elts
    if not all(isinstance(axis, ast.Call) and isinstance(axis.func, ast.Attribute) and axis.func.attr == name
               for axis, name in ((horizontal, 'x'), (vertical, 'y'))):
        raise ValueError('Unknown static text position')
    centre = ast.literal_eval(horizontal.args[0])
    baseline = ast.literal_eval(vertical.args[0])
    font = edit_script.kit_for(script).font(font_ref, 'body')
    settings = dict(text=text, x=centre, y=baseline, font=font, size=size / 1080, start=0,
                    end=edit_script.to_seconds(item['len']), entry=0, exit=0, **options)
    paths = [entry.resource for track in timeline_model.load(source).tracks for entry in track.items
             if entry.elem is not None and timeline_model.props(entry.elem).get(edit_script.ID_PROP) == item['id']]
    if len(paths) != 1 or Path(paths[0]).suffix.lower() not in STILLS:
        raise ValueError('Missing or ambiguous caption still')
    return Path(source).parent / paths[0], {'words': [settings], 'font': font}


def word_masks(settings, profile, height):
    """Expected phone-size glyph shapes and word boxes from the saved type, independently of clip pixels."""
    from letitedit.catalogs import fonts

    if settings.get('align', 'center') != 'center' or settings.get('reveal', 'none') != 'none':
        raise ValueError('Unverified caption alignment or reveal')
    font = settings['font']
    size = round(settings['size'] * profile['height'])
    if not 0 < size <= profile['height']:
        raise ValueError('Invalid caption size')
    face = fonts.pil_font(font['family'], size, font.get('weight', 400), font.get('italic', False))
    gap = settings.get('spacing', 0) * size
    scale = 360 / profile['width']
    text = settings['text']
    if not text.strip() or '\n' in text:
        raise ValueError('Expected one non-empty caption line')

    def advance(part):
        return face.getlength(part) + len(part) * gap

    if not 0 < advance(text) <= profile['width']:
        raise ValueError('Caption line does not fit the picture')
    origin = settings['x'] * 360 - advance(text) * scale / 2
    middle = settings['y'] * height
    half = size * scale * .65 + 2
    offset = 0
    for part in text.split():
        offset = text.index(part, offset)
        left = origin + advance(text[:offset]) * scale
        offset += len(part)
        right = origin + advance(text[:offset]) * scale
        box = (max(0, math.floor(left)), max(0, math.floor(middle - half)),
               min(360, math.ceil(right)), min(height, math.ceil(middle + half)))
        image = Image.new('L', (round(advance(part)) + size, size * 2))
        draw = ImageDraw.Draw(image)
        for index, character in enumerate(part):
            draw.text((size / 2 + advance(part[:index]), size), character, font=face, anchor='lm', fill=255)
        expected = np.asarray(image.crop(image.getbbox()))
        yield part, box, expected


def verify_letters(mask, expected, scale, text):
    left, top, width, height = cv2.boundingRect((mask >= 128).astype(np.uint8))
    if not width or not height or any(abs(actual - target * scale) > 2 + .12 * target * scale
                                      for actual, target in zip((height, width), expected.shape)):
        raise ValueError(f'Missing or misplaced glyphs for {text}')
    drawn = cv2.resize(expected, (width, height), interpolation=cv2.INTER_AREA)
    actual = mask[top:top + height, left:left + width]
    if not actual.std() or cv2.matchTemplate(actual, drawn, cv2.TM_CCOEFF_NORMED)[0, 0] < .6:
        raise ValueError(f'Caption mask does not match the letters of {text}')
