# -*- coding: utf-8 -*-
"""Teste definitivo de input: confere foco e tenta mover o cursor com RIGHT."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        async def status(tag):
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("%s focused=%s hwnd=%s" % (tag, d.get("focused"), d.get("hwnd")))
            return d

        await status("inicial")

        f = await c.call_tool("emu_focus", {})
        print("emu_focus:", f.content[0].text)
        await status("apos_focus")

        r = await c.call_tool("emu_press", {"buttons": ["RIGHT"], "hold_ms": 100})
        print("press RIGHT error:", r.is_error, "" if not r.is_error else r.content[0].text[:150])
        await c.call_tool("emu_wait", {"ms": 600})
        await status("apos_press")

        s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": "f RIGHT_cursor"})
        print("shot:", json.loads(s.content[0].text)["path"])


asyncio.run(main())
