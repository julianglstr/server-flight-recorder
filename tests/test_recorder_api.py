"""Contract tests against the shape of the recorder's /status response."""
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from datetime import datetime, timezone

from aiohttp import ClientConnectionError

# Import only the standalone API module; no Home Assistant runtime needed.
spec = importlib.util.spec_from_file_location("recorder_api", Path(__file__).parents[1] / "custom_components/server_flight_recorder/api.py")
api = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = api
spec.loader.exec_module(api)

NOW = 1798500000


def payload(status="ok"):
    return {"name": "Proxmox", "status": status, "now": NOW, "last_seen": NOW-2,
            "current": {"cpu": 12.5, "ram": 0, "temp": 41, "iowait": 0.1, "fan": 0,
                        "load": 1.1, "igpu": None, "watt": 8, "up": 1500,
                        "stuck_count": 0, "t2": NOW-2, "stuck": ["private"]},
            "reports": [{"start": NOW-100, "end": NOW-30, "id": 9, "logs": ["private"]},
                        {"start": NOW-200, "end": NOW-150, "id": 8}],
            "logs": [{"m": "confidential"}], "minutes": [], "samples": []}


class TestParsing(unittest.TestCase):
    def test_address(self):
        for raw, expected in (("192.168.1.50", "http://192.168.1.50:8090"),
                              ("recorder.local:8000", "http://recorder.local:8000"),
                              ("https://recorder.local/", "https://recorder.local:443"),
                              ("http://[fd00::1]:8090", "http://[fd00::1]:8090")):
            self.assertEqual(api.normalize_url(raw), expected)

    def test_reject_invalid_addresses(self):
        for raw in ("", "ftp://test", "http://name:99999", "http://name:0", "http://x/path",
                    "http://x?secret=1", "http://u:p@x", "http://name#tag", "bad host"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    api.normalize_url(raw)

    def test_live_and_zero_metrics(self):
        result = api.parse_status(payload())
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.metrics["cpu"], 12.5)
        self.assertEqual(result.metrics["ram"], 0)
        self.assertEqual(result.metrics["fan"], 0)
        self.assertIsNone(result.metrics["igpu"])
        self.assertEqual(result.last_seen, datetime.fromtimestamp(NOW-2, timezone.utc))
        self.assertEqual(result.last_outage, datetime.fromtimestamp(NOW-100, timezone.utc))
        self.assertEqual(result.last_outage_end, datetime.fromtimestamp(NOW-30, timezone.utc))
        self.assertNotIn("confidential", repr(result))
        self.assertNotIn("private", repr(result))

    def test_stale_metrics(self):
        for status in ("silent", "outage", "off", "waiting"):
            with self.subTest(status=status):
                result = api.parse_status(payload(status))
                self.assertEqual(result.status, status)
                self.assertTrue(all(v is None for v in result.metrics.values()))

    def test_waiting_missing_history(self):
        result=api.parse_status({"name":"Server", "status":"waiting", "current":None, "last_seen":0, "reports":[]})
        self.assertIsNone(result.last_seen)
        self.assertIsNone(result.last_outage)
        self.assertTrue(all(v is None for v in result.metrics.values()))

    def test_missing_and_invalid_metrics(self):
        p = payload()
        p["current"] = {"cpu": True, "ram": "12", "temp":float("nan"), "iowait":float("inf"), "watt":10**1000}
        self.assertTrue(all(v is None for v in api.parse_status(p).metrics.values()))

    def test_invalid_last_seen(self):
        p=payload()
        p["last_seen"]=0
        self.assertTrue(all(v is None for v in api.parse_status(p).metrics.values()))

    def test_invalid_structure(self):
        for p in (None, [], {}, {"status":"weird","name":"Server"}, {"status":"ok","name":""}):
            with self.assertRaises(api.RecorderError):
                api.parse_status(p)

    def test_newest_report_even_if_unsorted_and_ongoing(self):
        p=payload()
        p["reports"]=[{},{"start":"oops"}, {"start":NOW-200,"end":NOW-150}, {"start":NOW-10,"end":None}]
        r=api.parse_status(p)
        self.assertEqual(r.last_outage,datetime.fromtimestamp(NOW-10,timezone.utc))
        self.assertIsNone(r.last_outage_end)


class FakeContent:
    def __init__(self, chunks):
        self.chunks=chunks

    async def iter_chunked(self, size):
        for chunk in self.chunks:
            yield chunk


class FakeResponse:
    def __init__(self, status, chunks):
        self.status=status
        self.content=FakeContent(chunks)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


class FakeSession:
    def __init__(self, status=200, chunks=None, failure=None):
        self.status=status
        self.chunks=[json.dumps(payload()).encode()] if chunks is None else chunks
        self.failure=failure

    def get(self, url, **kwargs):
        self.request=(url,kwargs)
        if self.failure:
            raise self.failure
        return FakeResponse(self.status,self.chunks)


class TestHTTP(unittest.IsolatedAsyncioTestCase):
    async def test_get_only_no_redirect(self):
        s=FakeSession()
        result=await api.RecorderClient(s, "recorder.local").async_status()
        self.assertEqual(result.name,"Proxmox")
        self.assertEqual(s.request,("http://recorder.local:8090/status",{"allow_redirects":False}))

    async def test_http_errors(self):
        for code in (301, 403, 404, 500):
            with self.subTest(code=code):
                with self.assertRaisesRegex(api.RecorderError, f"HTTP {code}"):
                    await api.RecorderClient(FakeSession(code), "recorder.local").async_status()

    async def test_invalid_json(self):
        with self.assertRaises(api.RecorderError):
            await api.RecorderClient(FakeSession(chunks=[b"not json"]), "recorder.local").async_status()

    async def test_oversized_body(self):
        with self.assertRaisesRegex(api.RecorderError,"too large"):
            await api.RecorderClient(FakeSession(chunks=[b"x"*(api.MAX_BODY+1)]), "recorder.local").async_status()

    async def test_connection_and_timeout(self):
        for error in (ClientConnectionError("test"), asyncio.TimeoutError()):
            with self.subTest(error=type(error)):
                with self.assertRaises(api.RecorderError):
                    await api.RecorderClient(FakeSession(failure=error),"recorder.local").async_status()


if __name__=="__main__":
    unittest.main()
