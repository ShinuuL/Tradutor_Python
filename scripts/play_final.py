# -*- coding: utf-8 -*-
"""Confirma nome: START abre dialogo, LEFT move p/ はi, A confirma."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        steps = [
            {"op": "press", "buttons": ["START"], "hold_ms": 100},
            {"op": "wait", "ms": 800},
            {"op": "screenshot", "label": "e1_dialogo", "screen": "bottom"},
            {"op": "press", "buttons": ["LEFT"], "hold_ms": 80},
            {"op": "wait", "ms": 400},
            {"op": "screenshot", "label": "e2_hai_sel", "screen": "bottom"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "e3_confirmado", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "e4_proximo", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1800},
            {"op": "screenshot", "label": "e5_fala", "screen": "both"},
        ]
        r = await c.call_tool("emu_play", {"steps": json.dumps(steps)})
        if r.is_error:
            print("play error:", r.content[0].text[:500])
            return
        d = json.loads(r.content[0].text)
        print("elapsed_ms:", d["elapsed_ms"])
        for res in d["results"]:
            if res.get("op") == "screenshot":
                print("shot:", res["path"])


asyncio.run(main())
