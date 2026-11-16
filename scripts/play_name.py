# -*- coding: utf-8 -*-
"""Playbook: toca em おわる (tela de nome) e avanca ate dialogo."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        steps = [
            # Botao おわる [START] no canto inferior direito da tela do DS.
            {"op": "click", "x": 212, "y": 178},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "tocou_owaru", "screen": "both"},
            # Possivel confirmacao do nome.
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "pos_confirm", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "cena_pos_nome", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "cena_fala1", "screen": "both"},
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
