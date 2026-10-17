"""Persistent-connection fetchers (E-42): reuse, reconnect once on a dropped socket, status handling. No network."""

from __future__ import annotations

import http.client
from typing import Any

import pytest

from cts.data.binance_vision import BASE_URL, KeepAliveFetcher, VisionError
from cts.data.vision_listing import LISTING_BASE_URL, KeepAliveListingFetcher, ListingError, listing_url


class FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body


class FakeConnection(http.client.HTTPSConnection):
    """Scripted responses: each entry is a status/body pair or an exception to raise on ``request``."""

    created = 0

    def __init__(self, host: str, script: list[Any]) -> None:  # noqa: D107
        # no socket is ever opened: HTTPSConnection.__init__ only stores settings
        super().__init__(host, timeout=1.0)
        self.script = script
        self.paths: list[str] = []
        self.closed = False
        FakeConnection.created += 1

    def request(
        self, method: str, url: str, body: Any = None, headers: Any = None, *, encode_chunked: bool = False
    ) -> None:  # type: ignore[override]
        self.paths.append(url)
        nxt = self.script.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        self._next = nxt

    def getresponse(self) -> Any:
        status, body = self._next
        return FakeResponse(status, body)

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _reset_counter() -> None:
    FakeConnection.created = 0


def test_vision_fetcher_reuses_and_reconnects_once() -> None:
    script: list[Any] = [
        (200, b"abc  file.zip\n"),
        (404, b"<Error/>"),
        http.client.RemoteDisconnected("idle timeout"),  # dropped → reconnect, retry
        (200, b"ok"),
        OSError("reset"),
        OSError("reset again"),  # two failures in a row → VisionError
    ]
    conns: list[FakeConnection] = []

    def factory(host: str) -> http.client.HTTPSConnection:
        assert host == "data.binance.vision"
        c = FakeConnection(host, script)
        conns.append(c)
        return c

    fetch = KeepAliveFetcher(connection_factory=factory)
    url = f"{BASE_URL}/monthly/fundingRate/ADAUSDT/ADAUSDT-fundingRate-2020-02.zip.CHECKSUM"
    assert fetch(url) == b"abc  file.zip\n"
    assert fetch(url.replace("2020-02", "2019-01")) is None, "404 → None, connection kept"
    assert (
        len(conns) == 1
        and conns[0].paths[0] == "/data/futures/um/monthly/fundingRate/ADAUSDT/ADAUSDT-fundingRate-2020-02.zip.CHECKSUM"
    )
    assert fetch(url) == b"ok" and len(conns) == 2 and conns[0].closed and fetch.reconnects == 1
    with pytest.raises(VisionError, match="cannot fetch"):
        fetch(url)
    assert fetch.reconnects == 3 and fetch.requests == 3
    with pytest.raises(VisionError, match="outside"):
        fetch("https://example.com/x.zip")
    with pytest.raises(VisionError):
        KeepAliveFetcher(base_url="http://data.binance.vision/data/futures/um")


def test_vision_fetcher_non_200_is_an_error() -> None:
    fetch = KeepAliveFetcher(connection_factory=lambda host: FakeConnection(host, [(500, b"boom")]))
    with pytest.raises(VisionError, match="HTTP 500"):
        fetch(f"{BASE_URL}/monthly/fundingRate/X/X-fundingRate-2020-02.zip")


def test_listing_fetcher_guards_and_retries() -> None:
    script: list[Any] = [OSError("reset"), (200, b"<ListBucketResult/>"), (403, b"denied")]
    made: list[FakeConnection] = []

    def factory(host: str) -> http.client.HTTPSConnection:
        assert host == "s3-ap-northeast-1.amazonaws.com"
        c = FakeConnection(host, script)
        made.append(c)
        return c

    slept: list[float] = []
    fetch = KeepAliveListingFetcher(retries=3, sleep=slept.append, connection_factory=factory)
    url = listing_url("data/futures/um/monthly/fundingRate/")
    assert fetch(url) == b"<ListBucketResult/>" and slept == [1.0] and len(made) == 2
    assert made[1].paths == ["/data.binance.vision?prefix=data/futures/um/monthly/fundingRate/&max-keys=1000"]
    with pytest.raises(ListingError, match="HTTP 403"):
        fetch(url)
    with pytest.raises(ListingError, match="outside"):
        fetch(LISTING_BASE_URL + "/other")
