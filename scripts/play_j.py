# -*- coding: utf-8 -*-
"""Garante nome completo (5 chars) e testa START com hold maior."""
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

        # Preenche ate o maximo (nomes anteriores ficam em 4-5).
        for i in range(3):
            await c.call_tool("emu_press", {"buttons": ["A"], "hold_ms": 80})
            await c.call_tool("emu_wait", {"ms": 450})
        await snap("j1_cheio")

        # START com hold maior.
        r = await c.call_tool("emu_press", {"buttons": ["START"], "hold_ms": 200})
        if r.is_error:
            print("press error:", r.content[0].text[:200])
            return
        await c.call_tool("emu_wait", {"ms": 1200})
        await snap("j2_start")


asyncio.run(main())
