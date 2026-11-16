# -*- coding: utf-8 -*-
"""Fecha o loop da tela de nome com deteccao programatica.

Detecta:
- dialogo: regiao central com maioria de pixels brancos (caixa de confirmacao)
- teclado: regiao com maioria de pixels creme (grade do teclado)

Fluxo: A (garante nome) -> START ate abrir dialogo -> A (confirma) ->
se nao avancar, repete com LEFT antes do A.
"""
import asyncio
import json

from mcp import Client

from tradutordgames.mcp_server.emulator import (
    capture_client,
    compute_panels,
    crop_rgba,
    layout_area,
    load_layout_config,
    _require_window,
    _emu_reports_dir,
    encode_png,
)
from tradutordgames.mcp_server.server import mcp

DIALOG_RECT = {"x": 60, "y": 480, "width": 600, "height": 150}
KEYBOARD_RECT = {"x": 80, "y": 220, "width": 520, "height": 300}


def _panel():
    hwnd = _require_window()
    width, height, rgba = capture_client(hwnd)
    ax, ay, aw, ah = layout_area(hwnd)
    panels = compute_panels(aw, ah, load_layout_config(), origin=(ax, ay))
    pw, ph, prgba = crop_rgba(width, height, rgba, panels["bottom"])
    return pw, ph, prgba


def _ratio(pw, ph, prgba, rect, predicate):
    cw, ch, data = crop_rgba(pw, ph, prgba, rect)
    total = cw * ch
    hits = 0
    for i in range(total):
        r, g, b = data[i * 4], data[i * 4 + 1], data[i * 4 + 2]
        if predicate(r, g, b):
            hits += 1
    return hits / total if total else 0.0


def _white(r, g, b):
    return r > 210 and g > 210 and b > 210


def _cream(r, g, b):
    return r > 230 and 190 < g < 245 and b < 215


def detect():
    pw, ph, prgba = _panel()
    return {
        "dialog": round(_ratio(pw, ph, prgba, DIALOG_RECT, _white), 3),
        "keyboard": round(_ratio(pw, ph, prgba, KEYBOARD_RECT, _cream), 3),
    }


def save(label):
    pw, ph, prgba = _panel()
    path = _emu_reports_dir() / ("%s.png" % label)
    path.write_bytes(encode_png(pw, ph, prgba))
    print("shot:", path)


async def main():
    async with Client(mcp, raise_exceptions=False) as c:
        f = await c.call_tool("emu_focus", {})
        print("focus error:", f.is_error)

        async def press(btn, hold=90, wait=800):
            r = await c.call_tool("emu_press", {"buttons": [btn], "hold_ms": hold})
            if r.is_error:
                print("ERRO press", btn, ":", r.content[0].text[:120])
                return False
            await c.call_tool("emu_wait", {"ms": wait})
            return True

        # Estado base.
        d = detect()
        print("base:", d)

        # Garante nome nao-vazio (2 chars).
        if d["keyboard"] > 0.3:
            for _ in range(2):
                await press("A", 70, 350)
            d = detect()
            print("apos A:", d)

        # Abre o dialogo com START (ate 4 tentativas).
        dialog_open = d["dialog"] > 0.15
        for i in range(4):
            if dialog_open:
                break
            if not await press("START", 150, 900):
                return
            d = detect()
            print("tentativa START %d:" % (i + 1), d)
            dialog_open = d["dialog"] > 0.15

        if not dialog_open:
            print("NAO ABRIU DIALOGO")
            save("diag_sem_dialogo")
            return

        save("diag_dialogo_aberto")

        # Confirma: A direto (cursor provavelmente em はi).
        if not await press("A", 90, 1300):
            return
        d = detect()
        print("apos A (sem LEFT):", d)

        if d["keyboard"] < 0.3 and d["dialog"] < 0.15:
            print("AVANCOU! teclado sumiu.")
            save("diag_avancou")
            return

        # Nao avancou: repete com LEFT antes do A.
        for i in range(3):
            if d["dialog"] <= 0.15:
                if not await press("START", 150, 900):
                    return
                d = detect()
                print("reabre %d:" % (i + 1), d)
                if d["dialog"] <= 0.15:
                    continue
            if not await press("LEFT", 80, 500):
                return
            if not await press("A", 90, 1300):
                return
            d = detect()
            print("apos LEFT+A %d:" % (i + 1), d)
            if d["keyboard"] < 0.3 and d["dialog"] < 0.15:
                print("AVANCOU com LEFT+A!")
                save("diag_avancou_left")
                return

        print("FIM sem avanco:", d)
        save("diag_fim")


asyncio.run(main())
