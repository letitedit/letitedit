"""Bounded, anonymous reads from the two public stock sources."""
import hashlib
import http.client
import io
import json
import os
import re
import struct
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

MAX_VIDEO = 192 * 1024**2
MAX_PREVIEW = 4 * 1024**2
MAX_JSON = 8 * 1024**2
VIDEO_SECONDS = 300                             # Archive's machines often give under 1 MB/s
USER_AGENT = 'letitedit/1.0 (+https://letitedit.app)'
# The site and its storage machines (ia800000.us, dn720000.ca); never web.archive.org, whose pages are other people's.
ARCHIVE_HOST = re.compile(r'(?:www\.)?archive\.org|[a-z]{2}[0-9]+\.[a-z]{2}\.archive\.org')
_lock = threading.Lock()
_last = {}


class Unavailable(RuntimeError):
    pass


def allowed_url(source, url):
    if not isinstance(url, str) or '\\' in url or any(ord(c) < 33 for c in url):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' or parsed.username is not None or parsed.port not in (None, 443):
            return False
        host = parsed.hostname or ''
    except ValueError:
        return False
    if source == 'archive':
        return bool(ARCHIVE_HOST.fullmatch(host))
    return source == 'commons' and host in ('commons.wikimedia.org', 'upload.wikimedia.org', 'thumb.wikimedia.org')


def pace(source):
    with _lock:
        delay = _last.get(source, 0) + 0.55 - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _last[source] = time.monotonic()


class SourceRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def __init__(self, source):
        self.source = source

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(self.source, newurl):
            raise Unavailable('The redirect left the source, so the file was refused.')
        pace(self.source)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_url(source, url):
    if not allowed_url(source, url):
        raise Unavailable('The address is outside this stock source.')
    pace(source)
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    return urllib.request.build_opener(SourceRedirect(source)).open(req, timeout=8)


def _transfer(source, url, stream, limit, seconds, expected=None):
    deadline = time.monotonic() + seconds
    count = 0
    try:
        with open_url(source, url) as response:
            length = response.headers.get('Content-Length')
            announced = int(length) if length is not None else None
            if announced is not None and (announced > limit or announced < 0):
                raise Unavailable(f'The file exceeds the {limit / 1024**2:g} MiB limit or reports an invalid size.')
            if announced is not None and expected is not None and announced != expected:
                raise Unavailable('The file size changed at the source. Try the search again.')
            while time.monotonic() < deadline:
                chunk = response.read1(min(256 * 1024, limit - count + 1))
                if not chunk:
                    if count == 0 or any(n is not None and n != count for n in (announced, expected)):
                        raise Unavailable('The source returned an incomplete file.')
                    return count
                count += len(chunk)
                if count > limit:
                    raise Unavailable(f'The file exceeds the {limit / 1024**2:g} MiB limit.')
                stream.write(chunk)
            raise Unavailable('The source took too long to finish the download.')
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise Unavailable(f'This PC could not reach {source} or finish reading its reply.') from exc


def get_json(source, url, params=None):
    if params:
        url += '?' + urllib.parse.urlencode(params)
    buf = io.BytesIO()
    _transfer(source, url, buf, MAX_JSON, 20)
    try:
        data = json.loads(buf.getvalue().decode('utf-8-sig'))
    except (ValueError, UnicodeError) as exc:
        raise Unavailable('The stock source returned unreadable metadata.') from exc
    if not isinstance(data, dict) or 'error' in data:
        raise Unavailable('The stock source could not answer this request.')
    return data


def _verify(path, suffix, digest):
    with path.open('rb') as stream:
        head = stream.read(12)
        if digest:
            stream.seek(0)
            if hashlib.file_digest(stream, digest[0]).hexdigest() != digest[1]:
                raise Unavailable('The bytes do not match the file listed by the source.')
    if suffix == '.jpg':
        from PIL import Image
        try:
            # Only plain pictures: Pillow hands some other formats to programs of their own.
            with Image.open(path, formats=('JPEG', 'PNG', 'GIF', 'WEBP')) as img:
                if img.width * img.height > 16_000_000:
                    raise Unavailable('The preview is too large to open.')
                img.thumbnail((640, 640))
                rgb = img.convert('RGB')
        except Image.DecompressionBombError as exc:
            raise Unavailable('The preview is too large to open.') from exc
        except (SyntaxError, EOFError, struct.error) as exc:
            raise Unavailable('The preview could not be read.') from exc
        rgb.save(path, format='JPEG')
    elif not ((suffix == '.mp4' and head[4:8] == b'ftyp') or
              (suffix == '.webm' and head.startswith(b'\x1a\x45\xdf\xa3')) or
              (suffix == '.ogv' and head.startswith(b'OggS'))):
        raise Unavailable('The source returned a different kind of file.')


def download(source, url, target, expected, limit, digest=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.part', delete=False) as out:
            partial = Path(out.name)
            count = _transfer(source, url, out, limit, VIDEO_SECONDS if limit > MAX_PREVIEW else 30, expected)
        _verify(partial, target.suffix, digest)
        os.replace(partial, target)
        return count
    except (OSError, ValueError) as exc:
        raise Unavailable('The stock file could not be verified or saved on this PC.') from exc
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
