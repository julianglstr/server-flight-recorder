"""Isolated real Home Assistant smoke test using only synthetic loopback data.

Requires Home Assistant 2026.11.0 and Python 3.14. Run directly.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import shutil
import sys
import tempfile

from aiohttp import ClientSession, web
from unittest.mock import patch
from homeassistant import bootstrap, config_entries, loader
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry

DOMAIN = "server_flight_recorder"
NOW = 1798500000
PAYLOAD = {"name": "Test server", "status": "ok", "now": NOW, "last_seen": NOW-2,
           "current": {"cpu": 12.5, "ram": 42, "temp": 41, "t2": NOW-2},
           "reports": [], "logs": [{"m": "synthetic-only"}]}


async def main():
    status = 200

    async def route(request):
        return web.json_response(PAYLOAD, status=status)

    app=web.Application()
    app.router.add_get("/status", route)
    runner=web.AppRunner(app)
    await runner.setup()
    site=web.TCPSite(runner,"127.0.0.1",0)
    await site.start()
    address=f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        with tempfile.TemporaryDirectory(prefix="flight-ha-") as config_dir:
            shutil.copytree(Path(__file__).parents[1] / "custom_components", Path(config_dir)/"custom_components")
            sys.path.insert(0, config_dir)
            hass=HomeAssistant(config_dir)
            loader.async_setup(hass)
            config={"homeassistant":{"name":"Test","latitude":0,"longitude":0,"elevation":0,"unit_system":"metric","time_zone":"UTC","country":"DE","currency":"EUR"}}
            session=ClientSession()
            # Use a real local HTTP client without activating HA multicast discovery in CI.
            session_patch=patch('homeassistant.helpers.aiohttp_client.async_get_clientsession',return_value=session)
            session_patch.start()
            try:
                assert await bootstrap.async_from_config_dict(config, hass) is hass
                await hass.async_start()
                result=await hass.config_entries.flow.async_init(DOMAIN, context={"source":config_entries.SOURCE_USER})
                assert result["type"] == FlowResultType.FORM, result
                result=await hass.config_entries.flow.async_configure(result["flow_id"], {"url":"ftp://invalid"})
                assert result["type"] == FlowResultType.FORM and result["errors"]["url"]=="invalid_url", result
                status=403
                result=await hass.config_entries.flow.async_configure(result["flow_id"], {"url":address})
                assert result["type"]==FlowResultType.FORM and result["errors"]["base"]=="cannot_connect", result
                status=200
                result=await hass.config_entries.flow.async_configure(result["flow_id"], {"url":address})
                assert result["type"] == FlowResultType.CREATE_ENTRY, result
                entry=result["result"]
                await hass.async_block_till_done()
                assert entry.state == config_entries.ConfigEntryState.LOADED, entry.state
                registry=entity_registry.async_get(hass)
                def state(platform, key):
                    eid=registry.async_get_entity_id(platform,DOMAIN,f"{entry.entry_id}_{key}")
                    assert eid, (platform,key)
                    return hass.states.get(eid).state
                for key in ("status","cpu","ram","temp","iowait","load","igpu","watt","fan","up","stuck_count","last_seen","last_outage","last_outage_end"):
                    state("sensor",key)
                assert state("sensor","cpu")=="12.5"
                assert state("sensor","ram")=="42"
                assert state("sensor","temp")=="41"
                assert state("sensor","status")=="ok"
                assert state("binary_sensor","reporting")=="on"
                assert state("binary_sensor","outage")=="off"
                print("PASS: genuine HA config flow, entity registration, metrics and live state", flush=True)
                # Duplicate must not create another device.
                result=await hass.config_entries.flow.async_init(DOMAIN, context={"source":config_entries.SOURCE_USER})
                result=await hass.config_entries.flow.async_configure(result["flow_id"], {"url":address+"/"})
                assert result["type"]==FlowResultType.ABORT and result["reason"]=="already_configured", result
                print("PASS: duplicate config flow blocked", flush=True)
                PAYLOAD["status"]="outage"
                PAYLOAD["reports"]=[{"start": NOW-45, "end":None}]
                await entry.runtime_data.async_refresh()
                await hass.async_block_till_done()
                assert state("sensor","cpu")==STATE_UNAVAILABLE
                assert state("sensor","status")=="outage"
                assert state("binary_sensor","outage")=="on"
                assert state("binary_sensor","reporting")=="off"
                assert state("sensor","last_outage") not in ("unknown","unavailable")
                status=503
                await entry.runtime_data.async_refresh()
                await hass.async_block_till_done()
                assert state("binary_sensor","outage")==STATE_UNAVAILABLE
                assert state("sensor","status")==STATE_UNAVAILABLE
                status=200
                PAYLOAD["status"]="ok"
                await entry.runtime_data.async_refresh()
                await hass.async_block_till_done()
                assert state("sensor","cpu")=="12.5"
                assert state("binary_sensor","outage")=="off"
                print("PASS: outage, stale measurements, unavailable receiver, recovery", flush=True)
                assert await hass.config_entries.async_unload(entry.entry_id)
                assert entry.state == config_entries.ConfigEntryState.NOT_LOADED
                print("PASS: integration unload", flush=True)
            finally:
                await hass.async_stop(force=True)
                session_patch.stop()
                await session.close()
    finally:
        await runner.cleanup()


if __name__=="__main__":
    asyncio.run(main())
