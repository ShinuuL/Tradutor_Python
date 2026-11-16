# -*- coding: utf-8 -*-
"""Espera o boot, foca e captura para localizar o titulo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        # Espera o boot.
        await c.call_tool("emu_wait", {"ms": 7000})

        for i in range(3):
            await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            d = json.loads(st.content[0].text)
            print("foco %d: focused=%s" % (i + 1, d.get("focused")))
            if d.get("focused"):
                break
            await c.call_tool("emu_wait", {"ms": 500})

        async def snap(label, screen="both"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        await snap("boot1")
        await c.call_tool("emu_wait", {"ms": 5000})
        await snap("boot2")


asyncio.run(main())
