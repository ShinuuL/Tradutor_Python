# -*- coding: utf-8 -*-
"""Rodada de validacao em tela: foco -> playbook -> screenshots."""
import asyncio
import json
import time

from mcp import Client

from tradutordgames.mcp_server.server import mcp


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        focused = False
        for attempt in range(3):
            f = await c.call_tool("emu_focus", {})
            st = await c.call_tool("emu_status", {})
            focused = json.loads(st.content[0].text)["focused"]
            print("tentativa", attempt, "focus_error:", f.is_error, "focused:", focused)
            if focused:
                break
            time.sleep(1.5)
        if not focused:
            print("SEM FOCO - pedir clique manual ao dev")
            return

        steps = [
            {"op": "wait", "ms": 3000},
            {"op": "screenshot", "label": "titulo", "screen": "both"},
            {"op": "press", "buttons": ["START"], "hold_ms": 80},
            {"op": "wait", "ms": 1200},
            {"op": "screenshot", "label": "menu_principal", "screen": "bottom"},
            {"op": "press", "buttons": ["A"], "hold_ms": 80},
            {"op": "wait", "ms": 1500},
            {"op": "screenshot", "label": "apos_a", "screen": "bottom"},
        ]
        r = await c.call_tool("emu_play", {"steps": json.dumps(steps)})
        if r.is_error:
            print("play error:", r.content[0].text[:400])
            return
        d = json.loads(r.content[0].text)
        print("elapsed:", d["elapsed_ms"])
        for shot in d["screenshots"]:
            print("shot:", shot)


asyncio.run(main())
