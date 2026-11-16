# -*- coding: utf-8 -*-
"""Playbook: escolhe genero, avanca dialogos, captura telas."""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        steps = [
            # Menino ja selecionado (cursor); confirma.
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "genero_conf", "screen": "both"},
            # Avanca eventuais dialogos de introducao.
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 900},
            {"op": "screenshot", "label": "dialogo1", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 900},
            {"op": "screenshot", "label": "dialogo2", "screen": "both"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 900},
            {"op": "screenshot", "label": "dialogo3", "screen": "both"},
            # Checkpoint para replay.
            {"op": "save_state", "slot": 1},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "dialogo4", "screen": "both"},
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
            elif res.get("op") == "save_state":
                print("state saved slot", res["slot"])


asyncio.run(main())
