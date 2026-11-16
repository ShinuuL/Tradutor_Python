# -*- coding: utf-8 -*-
"""Playbook: finaliza nome (START), avanca até dialogo com textos."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        steps = [
            # Tela de nome: おわる [START] — finaliza com o nome default.
            {"op": "press", "buttons": ["START"], "hold_ms": 100},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "apos_nome", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1000},
            {"op": "screenshot", "label": "confirma_nome", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "cena1", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "cena2", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "cena3", "screen": "both"},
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
