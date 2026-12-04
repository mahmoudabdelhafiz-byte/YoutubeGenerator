"""Tiny HTTP helpers on urllib, so the project needs nothing outside the standard library."""
import json
import shutil
import urllib.error
import urllib.request


class HTTPError(RuntimeError):
    def __init__(self, status, body, url):
        super().__init__(f"HTTP {status} from {url}: {body[:400]}")
        self.status, self.body, self.url = status, body, url


def request(method, url, headers=None, body=None, timeout=120):
    data = None
    headers = dict(headers or {})
    if body is not None and not isinstance(body, (bytes, bytearray)):
        data = json.dumps(body).encode("utf-8")
        headers.setdefault("content-type", "application/json")
    elif body is not None:
        data = bytes(body)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, dict(r.headers), raw
    except urllib.error.HTTPError as e:
        raise HTTPError(e.code, e.read().decode("utf-8", "replace"), url) from e


def get_json(url, headers=None, timeout=60):
    _, _, raw = request("GET", url, headers, timeout=timeout)
    return json.loads(raw.decode("utf-8"))


def post_json(url, body, headers=None, timeout=120):
    _, _, raw = request("POST", url, headers, body, timeout=timeout)
    return json.loads(raw.decode("utf-8")) if raw else {}


def download(url, dest, timeout=600):
    with urllib.request.urlopen(url, timeout=timeout) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
