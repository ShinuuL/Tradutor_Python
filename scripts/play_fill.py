# -*- coding: utf-8 -*-
"""Preenche o nome ate 5 chars, entao START para abrir a confirmacao."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def snap(label):
            s = await c.call_tool("emu_screenshot", {"screen": "bottom", "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        await snap("i0_base")

        for i in range(1, 6):
            r = await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
            if r.is_error:
                print("press A error:", r.content[0].text[:150])
                return
            await c.call_tool("emu_wait", {"ms": 500})
            await snap(f"i{i}_fill")

        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 100})
        if r.is_error:
            print("press START error:", r.content[0].text[:150])
            return
        await c.call_tool("emu_wait", {"ms": 900})
        await snap("i6_start")


asyncio.run(main())
