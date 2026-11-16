# -*- coding: utf-8 -*-
"""Playbook: confirma nome (はい via toque) e avanca ate a primeira fala."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        steps = [
            # Reabre a caixa de confirmacao (botao おわる).
            {"op": "click", "x": 212, "y": 178},
            {"op": "wait", "ms": 1000},
            # Botao はi na caixa de confirmacao (centro ~ x=1229,y=699 janela).
            {"op": "click", "x": 72, "y": 144},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "apos_hai", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "transicao", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1800},
            {"op": "screenshot", "label": "fala1", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "fala2", "screen": "both"},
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
            elif res.get("op") == "click":
                print("click touch", res["touch"], "-> client", res["client_xy"])


asyncio.run(main())
