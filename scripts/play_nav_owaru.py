# -*- coding: utf-8 -*-
"""Foco robusto: AppActivate (VB) via subprocess oculto + emu_focus com retry."""
import asyncio
import json
import subprocess
import time

from mcp import Client

from tradutordgames.mcp_server.server import mcp

_PS = (
    "Add-Type -AssemblyName Microsoft.VisualBasic; "
    "$p = Get-Process melonDS -ErrorAction SilentlyContinue; "
    "if ($p) { [Microsoft.VisualBasic.Interaction]::AppActivate($p.Id) }"
)


def app_activate():
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", _PS],
        creationflags=0x08000000,  # CREATE_NO_WINDOW
        check=False,
    )
    time.sleep(1.0)


async def ensure_focus(c, tries=5):
    for i in range(tries):
        app_activate()
        await c.call_tool("emu_focus", {})
        st = await c.call_tool("emu_status", {})
        d = json.loads(st.content[0].text)
        print("foco %d: focused=%s" % (i + 1, d.get("focused")))
        if d.get("focused"):
            return True
        await c.call_tool("emu_wait", {"ms": 500})
    return False


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        if not await ensure_focus(c):
            print("SEM FOCO")
            return

        async def snap(label, screen="bottom"):
            s = await c.call_tool("emu_screenshot", {"screen": screen, "label": label})
            print(label, "->", json.loads(s.content[0].text)["path"])

        async def press(btn, hold=100, wait=600):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO", btn, r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        await snap("w0_estado")

        # Preenche 3 chars.
        for _ in range(3):
            await press("A", 90, 450)
        await snap("w1_nome3")

        # Navega para baixo (3x) — a selecao pode sair do grid.
        for n in range(1, 4):
            await press("DOWN", 100, 500)
            await snap("w2_down%d" % n)


asyncio.run(main())
