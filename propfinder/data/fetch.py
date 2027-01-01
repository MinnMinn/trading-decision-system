"""Downloads from public data hosts. Bytes are size-capped and only ever parsed, never executed."""
import hashlib
import urllib.error
import urllib.request


class BadData(ValueError):
    """The bytes are not what this source publishes."""


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise BadData(f"redirected away from https: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(request, timeout):
    return urllib.request.build_opener(HttpsOnly).open(request, timeout=timeout)  # fetch() has checked the scheme


def fetch(url, max_bytes, timeout=60, opener=_open, into=None):
    """The body, or None when the host has no such file. With `into`, the body goes to that open file, never held in
    memory, and its SHA-256 is returned."""
    if not url.startswith("https://"):
        raise BadData(f"only https is allowed: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with opener(request, timeout=timeout) as reply:
            if into is not None:
                return _copy(reply, into, max_bytes, url)
            body = reply.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if len(body) > max_bytes:
        raise BadData(f"larger than {max_bytes} bytes: {url}")
    return body


def _copy(reply, into, max_bytes, url):
    digest, size = hashlib.sha256(), 0
    while part := reply.read(2**20):
        size += len(part)
        if size > max_bytes:
            raise BadData(f"larger than {max_bytes} bytes: {url}")
        digest.update(part)
        into.write(part)
    return digest.hexdigest()
