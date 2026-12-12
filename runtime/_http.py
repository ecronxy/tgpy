"""Small async HTTP surface backed by the Telegram SDK."""

import json as codec
from _tg import rpc


def quote(value, safe="/"):
    result = []
    for byte in str(value).encode("utf-8"):
        c = chr(byte)
        if (
            c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"
            or c in safe
        ):
            result.append(c)
        else:
            result.append("%{:02X}".format(byte))
    return "".join(result)


def quote_plus(value, safe=""):
    return quote(value, safe + " ").replace(" ", "+")


def urlencode(query, doseq=False):
    items = query.items() if isinstance(query, dict) else query
    result = []
    for key, value in items:
        values = value if doseq and isinstance(value, (list, tuple)) else [value]
        for v in values:
            result.append(quote_plus(key) + "=" + quote_plus(v))
    return "&".join(result)


class ClientError(Exception):
    pass


class ClientResponseError(ClientError):
    def __init__(self, status):
        self.status = status
        super().__init__("HTTP " + str(status))


class HTTPError(Exception):
    pass


class HTTPStatusError(HTTPError):
    def __init__(self, response):
        self.response = response
        super().__init__("HTTP " + str(response.status_code))


class _Headers(dict):
    def __getitem__(self, key):
        return dict.__getitem__(self, key.lower())

    def get(self, key, default=None):
        return dict.get(self, key.lower(), default)


class ClientResponse:
    def __init__(self, reply):
        self.status = reply["status"]
        self.ok = self.status < 400
        self.url = reply["url"]
        self.headers = _Headers({k.lower(): v for k, v in reply["headers"].items()})
        self._text = reply["text"]

    async def text(self):
        return self._text

    async def json(self):
        return codec.loads(self._text)

    def raise_for_status(self):
        if not self.ok:
            raise ClientResponseError(self.status)


class Response:
    def __init__(self, reply):
        self.status_code = reply["status"]
        self.is_success = 200 <= self.status_code < 300
        self.url = reply["url"]
        self.headers = _Headers({k.lower(): v for k, v in reply["headers"].items()})
        self.text = reply["text"]

    def json(self):
        return codec.loads(self.text)

    def raise_for_status(self):
        if not self.is_success:
            raise HTTPStatusError(self)
        return self


class _Request:
    def __init__(self, work):
        self.work = work

    def __iter__(self):
        return (yield from self.work)

    __await__ = __iter__

    async def __aenter__(self):
        return await self.work

    async def __aexit__(self, *exc):
        pass


class _Client:
    def __init__(self, base_url="", *, headers=None):
        self.base_url = str(base_url)
        self.headers = headers or {}
        self.closed = False

    async def __aenter__(self):
        if self.closed:
            raise RuntimeError("session is closed")
        return self

    async def __aexit__(self, *exc):
        self.closed = True

    async def _send(
        self,
        method,
        url,
        *,
        params=None,
        headers=None,
        json=None,
        data=None,
        content=None,
    ):
        if self.closed:
            raise RuntimeError("session is closed")
        if not url.startswith(("https://", "http://")):
            url = self.base_url.rstrip("/") + "/" + url.lstrip("/")
        if not url.startswith(("https://", "http://")):
            raise ValueError("HTTP URL required")
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params, True)
        hdr = {k.lower(): v for k, v in self.headers.items()}
        for k, v in (headers or {}).items():
            hdr[k.lower()] = v
        if sum(x is not None for x in (json, data, content)) > 1:
            raise ValueError("choose a single request body")
        if json is not None:
            content = codec.dumps(json)
            hdr.setdefault("content-type", "application/json")
        if isinstance(data, dict):
            content = urlencode(data, True)
            hdr.setdefault("content-type", "application/x-www-form-urlencoded")
        elif data is not None:
            content = data
        if content is not None and not isinstance(content, str):
            raise TypeError("only text, form and JSON requests are supported")
        try:
            reply = await rpc(
                "$http", method_name=method.upper(), url=url, headers=hdr, body=content
            )
        except RuntimeError as e:
            raise self.error(str(e))
        return self.response(reply)

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def patch(self, url, **kw):
        return self.request("PATCH", url, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)


class ClientSession(_Client):
    response = ClientResponse
    error = ClientError

    def request(self, method, url, **kw):
        return _Request(self._send(method, url, **kw))

    async def close(self):
        self.closed = True


class AsyncClient(_Client):
    response = Response
    error = HTTPError

    async def request(self, method, url, **kw):
        return await self._send(method, url, **kw)

    async def aclose(self):
        self.closed = True
