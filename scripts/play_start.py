# -*- coding: utf-8 -*-
"""Pressiona START e captura para provar input no titulo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        st = await c.call_tool("emu_status", {})
        print("focused:", json.loads(st.content[0].text)["focused"])

        steps = [
            {"op": "screenshot", "label": "antes_start", "screen": "bottom"},
            {"op": "press", "buttons": ["START"], "hold_ms": 100},
            {"op": "wait", "ms": 1000},
            {"op": "screenshot", "label": "depois_start", "screen": "bottom"},
            {"op": "press", "buttons": ["START"], "hold_ms": 100},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "depois_start2", "screen": "bottom"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "depois_a", "screen": "bottom"},
        ]
        r = await c.call_tool("emu_play", {"steps": json.dumps(steps)})
        if r.is_error:
            print("play error:", r.content[0].text[:400])
            return
        d = json.loads(r.content[0].text)
        for res in d["results"]:
            if res.get("op") == "screenshot":
                print("shot:", res["path"])


asyncio.run(main())
