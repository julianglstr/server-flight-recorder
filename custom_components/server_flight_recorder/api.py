"""Read-only API client for Server Flight Recorder."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession

STATUS_VALUES = ("waiting", "ok", "silent", "outage", "off")
METRICS = ("cpu", "ram", "temp", "iowait", "load", "igpu", "watt", "fan", "up", "stuck_count")
MAX_BODY = 2 * 1024 * 1024


class RecorderError(Exception):
    """The recorder could not be contacted or returned invalid data."""


def normalize_url(value: str) -> str:
    """Accept hostname/IP (port 8090) or an explicit HTTP(S) base URL."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing address")
    value = value.strip()
    if any(ch.isspace() for ch in value):
        raise ValueError("Invalid address")
    explicit = "://" in value
    url = urlsplit(value if explicit else "http://" + value)
    if (url.scheme not in ("http", "https") or not url.hostname
            or url.username is not None or url.password is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Enter a host or base HTTP(S) URL")
    port = url.port
    if port == 0:
        raise ValueError("Invalid port")
    host = url.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port is None:
        port = 443 if url.scheme == "https" else 8090
    return f"{url.scheme}://{host}:{port}"


def number(value):
    """Return a finite JSON number, excluding booleans."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return value
        except OverflowError:
            pass
    return None


def timestamp(value) -> datetime | None:
    value = number(value)
    if value is None or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


@dataclass(frozen=True)
class Snapshot:
    name: str
    status: str
    last_seen: datetime | None
    metrics: dict[str, int | float | None]
    last_outage: datetime | None
    last_outage_end: datetime | None


def parse_status(payload) -> Snapshot:
    """Project the documented receiver response; do not retain raw logs."""
    if not isinstance(payload, dict) or payload.get("status") not in STATUS_VALUES:
        raise RecorderError("Invalid recorder response")
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise RecorderError("Invalid recorder name")
    status = payload["status"]
    last_seen = timestamp(payload.get("last_seen"))
    current = payload.get("current")
    # The receiver preserves the last sample while silent/off/outage. Do not
    # present it as live. Its own configured status determines freshness.
    fresh = status == "ok" and last_seen is not None and isinstance(current, dict)
    metrics = {key: number(current.get(key)) if fresh else None for key in METRICS}
    reports = payload.get("reports")
    valid_reports = []
    if isinstance(reports, list):
        for report in reports:
            if isinstance(report, dict) and (start := timestamp(report.get("start"))):
                valid_reports.append((start, timestamp(report.get("end"))))
    latest = max(valid_reports, key=lambda report: report[0], default=(None, None))
    return Snapshot(name.strip()[:120], status, last_seen, metrics, *latest)


class RecorderClient:
    """Use Home Assistant's shared aiohttp session, with bounded local reads."""

    def __init__(self, session: ClientSession, url: str) -> None:
        self._session = session
        self.url = normalize_url(url)

    async def async_status(self) -> Snapshot:
        try:
            async with asyncio.timeout(10):
                async with self._session.get(
                    self.url + "/status", allow_redirects=False
                ) as response:
                    if response.status != 200:
                        raise RecorderError(f"Recorder HTTP {response.status}")
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        body.extend(chunk)
                        if len(body) > MAX_BODY:
                            raise RecorderError("Recorder response too large")
                    return parse_status(json.loads(body))
        except (ClientError, TimeoutError, ValueError, UnicodeError) as err:
            raise RecorderError("Recorder unavailable or invalid response") from err
