import json as _json


class FakeResponse:
    def __init__(self, status=200, body=None, headers=None, text=None, chunks=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.text = text if text is not None else (_json.dumps(body) if body is not None else "")
        self._chunks = chunks or []

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def iter_content(self, chunk_size=1):
        yield from self._chunks


class FakeSession:
    """Scripted session: queue responses per (METHOD, url-substring)."""

    def __init__(self):
        self.script = []      # list of (method, substring, response or exception)
        self.calls = []

    def on(self, method, substring, response):
        self.script.append((method.upper(), substring, response))
        return self

    def _handle(self, method, url, **kw):
        self.calls.append((method.upper(), url, kw))
        for i, (m, sub, resp) in enumerate(self.script):
            if m == method.upper() and sub in url:
                self.script.pop(i)
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise AssertionError(f"unexpected call {method} {url}")

    def request(self, method, url, **kw):
        return self._handle(method, url, **kw)

    def get(self, url, **kw):
        return self._handle("GET", url, **kw)

    def post(self, url, **kw):
        return self._handle("POST", url, **kw)

    def put(self, url, **kw):
        return self._handle("PUT", url, **kw)
