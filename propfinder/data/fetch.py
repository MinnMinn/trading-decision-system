"""Downloads from public data hosts. Bytes are size-capped and only ever parsed, never executed."""
import urllib.error
import urllib.request


class BadData(ValueError):
    """The bytes are not what this source publishes."""


def _open(request, timeout):
    return urllib.request.urlopen(request, timeout=timeout)  # fetch() has checked the scheme


def fetch(url, max_bytes, timeout=60, opener=_open):
    """The body, or None when the host has no such file."""
    if not url.startswith("https://"):
        raise BadData(f"only https is allowed: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with opener(request, timeout=timeout) as reply:
            body = reply.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if len(body) > max_bytes:
        raise BadData(f"larger than {max_bytes} bytes: {url}")
    return body
