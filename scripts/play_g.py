# -*- coding: utf-8 -*-
"""Diagnostico: nome completo (5 chars) + START -> dialogo? captura unica."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        # Estado base: teclado com nome.
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "g0_base"})
        print("g0:", json.loads(s.content[0].text)["path"])

        # START com nome completo.
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 100})
        if r.is_error:
            print("press error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 900})
        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "g1_apos_start"})
        print("g1:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
