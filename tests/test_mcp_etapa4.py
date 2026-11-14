# -*- coding: utf-8 -*-
"""Testes do servidor MCP — ETAPA 4: tools de emulador (melonDS).

Cobertura (SEM emulador real: o backend Win32 e trocado por stubs):

- ``compute_panels``: geometria horizontal (config desta maquina: layout 2,
  Even, rot 0, gap 0) reproduz o ``ScreenLayout.cpp`` — 1920x984 com origem
  (0, 25) da menu bar do Qt da painéis (0,157,960,720)/(960,157,960,720);
  Natural/Vertical empilhados; ``swap`` troca; Hybrid/rotacao/sizing
  diferentes lancam ``ValueError``.
- ``touch_to_client``: centro do pixel DS -> janela; fora de 0..255/0..191
  lanca ``ValueError``.
- ``encode_png``/``crop_rgba``: PNG com assinatura/IHDR corretos e IDAT
  inflando para ``h*(1+4w)``; recorte fora dos limites lanca ``ValueError``.
- ``load_layout_config``/``load_keymap``: leitura de toml temporario;
  keymap parcial mescla com o fallback.
- Tools via ``Client(mcp)`` in-memory: ``emu_status`` monta payload com
  painels; ``emu_screenshot`` grava PNG SO em ``reports/emu/``; ``emu_press``
  envia os VKs do keymap; ``emu_click`` recusa coordenada fora da tela;
  ``emu_play`` executa a ordem dos passos e recusa ``op`` desconhecida;
  ``emu_state_*`` valida slot 1..8 (Shift+F1..F8); ``emu_launch`` com janela
  ja aberta devolve ``already_running`` (nao inicia segunda instancia) e sem
  ROM recusa; ``emu_wait`` valida 0..30000.
- resource ``emulador://regras`` devolve o doc de regras e o prompt
  ``validar_tela`` monta 2 mensagens com regras + playbook.
- Toda tool ``emu_*`` tem descricao EVIDENTE com a regra do screenshot.
"""
import json
import struct
import zlib
from pathlib import Path

import pytest
from mcp import Client

from tradutordgames.mcp_server import emulator
from tradutordgames.mcp_server.server import mcp

# Todas as testes assincronas usam o Client in-memory (padrao das etapas 2/3).
pytestmark = pytest.mark.anyio

HERE = Path(__file__).resolve().parent
TMP = HERE / "tmp_mcp_etapa4"
CREATED = []

# Janela sintetica: espelha a medida real da maquina do dev (menu bar 25 px,
# child de render 1920x984, layout horizontal com escala 3.75).
FAKE_Hwnd = 0x1234
FAKE_CLIENT = (1920, 1009)
FAKE_LAYOUT_AREA = (0, 25, 1920, 984)
FAKE_RGBA = b"\x10\x20\x30\xff" * (FAKE_CLIENT[0] * FAKE_CLIENT[1])


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with Client(mcp, raise_exceptions=False) as c:
        yield c


@pytest.fixture(autouse=True)
def stub_backend(monkeypatch):
    """Backend Win32 substituido: nenhum teste toca a janela real."""
    calls = {"keys": [], "chords": [], "clicks": [], "launched": []}

    monkeypatch.setattr(emulator, "find_emulator_window", lambda: FAKE_Hwnd)
    monkeypatch.setattr(emulator, "window_title", lambda hwnd: "[60/60] melonDS 1.1")
    monkeypatch.setattr(
        emulator, "window_client_size", lambda hwnd: FAKE_CLIENT
    )
    monkeypatch.setattr(emulator, "is_foreground", lambda hwnd: True)
    monkeypatch.setattr(emulator, "focus_window", lambda hwnd: True)
    monkeypatch.setattr(
        emulator, "layout_area", lambda hwnd: FAKE_LAYOUT_AREA
    )
    monkeypatch.setattr(
        emulator, "capture_client", lambda hwnd: (*FAKE_CLIENT, FAKE_RGBA)
    )
    monkeypatch.setattr(
        emulator,
        "send_key",
        lambda vk, hold_ms=80: calls["keys"].append((vk, hold_ms)),
    )
    monkeypatch.setattr(
        emulator,
        "send_chord",
        lambda vks, hold_ms=80: calls["chords"].append((list(vks), hold_ms)),
    )
    monkeypatch.setattr(
        emulator,
        "click_client",
        lambda hwnd, cx, cy, hold_ms=60: calls["clicks"].append(
            (cx, cy, hold_ms)
        ),
    )
    monkeypatch.setattr(
        emulator,
        "launch_emulator",
        lambda exe, rom: calls["launched"].append((str(exe), str(rom))) or 4242,
    )
    return calls


@pytest.fixture(scope="module", autouse=True)
def cleanup_tmp():
    TMP.mkdir(parents=True, exist_ok=True)
    yield
    for path in CREATED:
        with contextlib_suppress():
            Path(path).unlink()
    import shutil

    shutil.rmtree(TMP, ignore_errors=True)
    reports_emu = (
        Path(__file__).resolve().parents[1] / "reports" / "emu"
    )
    if reports_emu.is_dir():
        for png in reports_emu.glob("*_mcp_etapa4_*"):
            png.unlink(missing_ok=True)


class contextlib_suppress:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return True


def _json_payload(result):
    assert result.is_error is False
    return json.loads(result.content[0].text)


def _write_toml(name: str, content: str) -> Path:
    path = TMP / name
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Geometria (funcoes puras)
# ---------------------------------------------------------------------------


def test_compute_panels_horizontal_com_origem_da_menubar():
    # Config real da maquina: ScreenLayout=2 (Horizontal), Even, rot 0, gap 0.
    cfg = {
        "layout": 2, "sizing": 0, "rotation": 0,
        "gap": 0, "swap": False, "integer": False,
    }
    panels = emulator.compute_panels(1920, 984, cfg, origin=(0, 25))
    assert panels["layout"] == "horizontal"
    assert panels["scale"] == 3.75
    assert panels["top"] == {"x": 0, "y": 157, "width": 960, "height": 720}
    assert panels["bottom"] == {"x": 960, "y": 157, "width": 960, "height": 720}


def test_compute_panels_natural_empilha():
    cfg = {
        "layout": 0, "sizing": 0, "rotation": 0,
        "gap": 0, "swap": False, "integer": False,
    }
    panels = emulator.compute_panels(512, 768, cfg)
    assert panels["layout"] == "natural"
    # 256x192 x2 empilhados com escala 2.0 centralizados.
    assert panels["top"]["x"] == 0 and panels["top"]["width"] == 512
    assert panels["top"]["y"] == 0
    assert panels["bottom"]["x"] == 0
    assert panels["bottom"]["y"] == 384
    assert panels["bottom"]["height"] == 384


def test_compute_panels_swap_e_limites():
    base = {"layout": 2, "sizing": 0, "rotation": 0,
            "gap": 0, "swap": True, "integer": False}
    panels = emulator.compute_panels(1920, 984, base)
    # swap: o painel direito vira "top".
    assert panels["top"]["x"] == 960
    assert panels["bottom"]["x"] == 0

    for bad in (
        {"layout": 3, "sizing": 0, "rotation": 0,  # Hybrid
         "gap": 0, "swap": False, "integer": False},
        {"layout": 2, "sizing": 0, "rotation": 1,  # rot 90
         "gap": 0, "swap": False, "integer": False},
        {"layout": 2, "sizing": 4, "rotation": 0,  # TopOnly
         "gap": 0, "swap": False, "integer": False},
    ):
        with pytest.raises(ValueError):
            emulator.compute_panels(1920, 984, bad)


def test_touch_to_client_centro_do_pixel_e_limites():
    panel = {"x": 960, "y": 157, "width": 960, "height": 720}
    # Centro do pixel (0,0) da tela do DS.
    assert emulator.touch_to_client(0, 0, panel) == (962, 159)
    # Canto oposto: (255, 191) -> dentro do painel.
    cx, cy = emulator.touch_to_client(255, 191, panel)
    assert 960 <= cx < 1920 and 157 <= cy < 877
    with pytest.raises(ValueError):
        emulator.touch_to_client(256, 0, panel)
    with pytest.raises(ValueError):
        emulator.touch_to_client(0, 192, panel)


def test_encode_png_roundtrip_e_crop():
    rgba = b"\x01\x02\x03\xff" * 4  # 2x2
    png = emulator.encode_png(2, 2, rgba)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    # IHDR: width/height 8 bits na posicao 16..24.
    assert struct.unpack(">II", png[16:24]) == (2, 2)
    # IDAT infla para h * (1 + 4*w) com filtro 0 por linha.
    pos, idat = 8, b""
    while pos < len(png):
        length, tag = struct.unpack(">I4s", png[pos:pos + 8])
        if tag == b"IDAT":
            idat += png[pos + 8:pos + 8 + length]
        pos += 12 + length
    raw = zlib.decompress(idat)
    assert len(raw) == 2 * (1 + 8)
    assert all(raw[i] == 0 for i in range(0, len(raw), 9))

    # Recorte 1x1 a partir de (1, 0) de uma faixa 2x1.
    strip = b"\xaa\xbb\xcc\xff" + b"\x11\x22\x33\xff"
    w, h, cropped = emulator.crop_rgba(2, 1, strip, {"x": 1, "y": 0,
                                                      "width": 1, "height": 1})
    assert (w, h) == (1, 1)
    assert cropped == b"\x11\x22\x33\xff"
    with pytest.raises(ValueError):
        emulator.crop_rgba(2, 1, strip, {"x": 5, "y": 0,
                                         "width": 1, "height": 1})


def test_load_layout_config_e_keymap_de_toml_temporario():
    toml = _write_toml(
        "layout.toml",
        "[Instance0.Window0]\n"
        "ScreenLayout = 1\nScreenSizing = 0\nScreenRotation = 0\n"
        "ScreenGap = 4\nScreenSwap = true\nIntegerScaling = false\n",
    )
    cfg = emulator.load_layout_config(toml)
    assert cfg == {
        "layout": 1, "sizing": 0, "rotation": 0,
        "gap": 4, "swap": True, "integer": False,
    }
    # Arquivo ausente: defaults do melonDS (Natural/Even/rot0/gap0).
    defaults = emulator.load_layout_config(TMP / "nao_existe.toml")
    assert defaults["layout"] == 0 and defaults["gap"] == 0

    kb = _write_toml(
        "keymap.toml",
        "[Instance0.Keyboard]\nA = 65\nB = 66\n",
    )
    keymap, source = emulator.load_keymap(kb)
    # Parcial: o que existe no toml vale, o resto fica no padrao.
    assert keymap["A"] == 65 and keymap["B"] == 66
    assert keymap["START"] == 0x0D and keymap["UP"] == 0x57
    assert source == "padrao+toml"


# ---------------------------------------------------------------------------
# Tools (Client in-memory)
# ---------------------------------------------------------------------------


async def test_emu_status_monta_painels_e_nao_escreve(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        payload = _json_payload(await client.call_tool("emu_status", {}))
    assert payload["running"] is True
    assert payload["hwnd"] == FAKE_Hwnd
    assert payload["focused"] is True
    assert payload["layout_area"] == list(FAKE_LAYOUT_AREA)
    assert payload["panels"]["bottom"] == {
        "x": 960, "y": 157, "width": 960, "height": 720,
    }
    assert payload["keymap"]["A"] == 0x5A
    assert payload["reports_dir"].endswith(str(Path("reports") / "emu"))


async def test_emu_screenshot_grava_png_somente_em_reports(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        payload = _json_payload(
            await client.call_tool(
                "emu_screenshot",
                {"screen": "bottom", "label": "mcp_etapa4_teste"},
            )
        )
    path = Path(payload["path"])
    CREATED.append(path)
    assert path.is_file()
    # Fora da arvore do jogo e dentro de reports/emu/.
    assert path.parent.name == "emu"
    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    # Recorte do painel inferior: 960x720 (escala 3.75 da tela do DS).
    assert (payload["width"], payload["height"]) == (960, 720)
    assert payload["screen"] == "bottom"
    assert "emu_click" in payload["note"]


async def test_emu_press_envia_vks_do_keymap(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        payload = _json_payload(
            await client.call_tool(
                "emu_press", {"buttons": ["A", "START"], "hold_ms": 70}
            )
        )
    assert payload["sent"] == ["A", "START"]
    assert stub_backend["keys"] == [(0x5A, 70), (0x0D, 70)]


async def test_emu_click_valida_coordenada_do_ds(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        # Recusa: x fora da tela do DS (0..255).
        bad = await client.call_tool("emu_click", {"x": 999, "y": 10})
        assert bad.is_error is True
        # Aceita: centro da tela inferior -> pixel da janela.
        payload = _json_payload(
            await client.call_tool("emu_click", {"x": 128, "y": 96})
        )
    assert payload["touch"] == [128, 96]
    assert payload["panel"]["x"] == 960
    assert stub_backend["clicks"], "clique deveria ter sido enviado"
    cx, cy, _hold = stub_backend["clicks"][0]
    assert 960 <= cx < 1920 and 157 <= cy < 877


async def test_emu_play_executa_ordem_e_recusa_op_desconhecida(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        steps = [
            {"op": "wait", "ms": 0},
            {"op": "press", "buttons": ["B"]},
            {"op": "screenshot", "label": "play_teste", "screen": "top"},
        ]
        payload = _json_payload(
            await client.call_tool("emu_play", {"steps": json.dumps(steps)})
        )
        assert [r["op"] for r in payload["results"]] == [
            "wait", "press", "screenshot",
        ]
        assert len(payload["screenshots"]) == 1
        path = Path(payload["screenshots"][0])
        CREATED.append(path)
        assert path.is_file()
        assert stub_backend["keys"], "press do passo deveria ter enviado tecla"

        bad = await client.call_tool(
            "emu_play", {"steps": [{"op": "teleportar"}]}
        )
        assert bad.is_error is True


async def test_emu_state_validate_slot_e_manda_shift_f(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        payload = _json_payload(
            await client.call_tool("emu_state_save", {"slot": 3})
        )
        assert payload == {"slot": 3, "action": "save_state"}
        load = _json_payload(
            await client.call_tool("emu_state_load", {"slot": 3})
        )
        assert load["action"] == "load_state"
        for slot in (0, 9):
            bad = await client.call_tool("emu_state_save", {"slot": slot})
            assert bad.is_error is True
    # save = Shift (0x10) + F3 (0x70+2); load = F3 solta.
    assert stub_backend["chords"] == [([0x10, 0x72], 80)]
    assert stub_backend["keys"] == [(0x72, 80)]


async def test_emu_launch_sem_rom_recusa_e_com_janela_ja_aberta(
    stub_backend,
):
    async with Client(mcp, raise_exceptions=False) as client:
        # Janela ja encontrada pelo stub -> nao inicia segunda instancia.
        payload = _json_payload(await client.call_tool("emu_launch", {}))
        assert payload["already_running"] is True
        assert stub_backend["launched"] == []

        # Sem ROM e com janela "fechada": recusa antes de lancar.
        stub_backend["launched"].clear()
        from tradutordgames.mcp_server import emulator as emu_mod

        original = emu_mod.find_emulator_window
        emu_mod.find_emulator_window = lambda: 0
        try:
            no_rom = await client.call_tool("emu_launch", {})
            assert no_rom.is_error is True
        finally:
            emu_mod.find_emulator_window = original
        assert stub_backend["launched"] == []


async def test_emu_wait_valida_intervalo(stub_backend):
    async with Client(mcp, raise_exceptions=False) as client:
        payload = _json_payload(await client.call_tool("emu_wait", {"ms": 0}))
        assert payload == {"ms": 0}
        bad = await client.call_tool("emu_wait", {"ms": 31000})
        assert bad.is_error is True


# ---------------------------------------------------------------------------
# Regras (resource + prompt) e descricoes das tools
# ---------------------------------------------------------------------------


async def test_resource_regras_e_prompt_validar_tela():
    async with Client(mcp, raise_exceptions=False) as client:
        resources = await client.list_resources()
        uris = [r.uri for r in resources.resources]
        assert "emulador://regras" in uris

        content = await client.read_resource("emulador://regras")
        text = content.contents[0].text
        assert "validação em tela" in text
        assert "emu_screenshot" in text
        assert "Gramática e pontuação PT-BR" in text

        prompt = await client.get_prompt(
            "validar_tela", {"contexto": "grupo 42-44"}
        )
        assert len(prompt.messages) == 2

        def msg_text(message):
            content = (
                message["content"] if isinstance(message, dict)
                else message.content
            )
            return content["text"] if isinstance(content, dict) else content.text

        instructions = msg_text(prompt.messages[0])
        user = msg_text(prompt.messages[1])
        assert "NUNCA declare tela validada sem screenshot" in instructions
        assert "grupo 42-44" in user
        assert "emu_play" in user


async def test_todas_as_tools_emu_tem_descricao_com_regra_de_screenshot():
    async with Client(mcp, raise_exceptions=False) as client:
        tools = await client.list_tools()
    emu_tools = [t for t in tools.tools if t.name.startswith("emu_")]
    assert len(emu_tools) == 10
    for tool in emu_tools:
        assert tool.description, "%s sem descricao" % tool.name
        assert "screenshot" in tool.description.lower(), (
            "%s sem regra de screenshot na descricao" % tool.name
        )
