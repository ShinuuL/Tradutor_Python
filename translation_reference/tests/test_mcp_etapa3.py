# -*- coding: utf-8 -*-
"""Testes do servidor MCP — ETAPA 3: apply/restore gated + resources + prompt.

PRÉ-REQUISITO BLOQUEANTE da etapa: todo ``game_id``/parametro de URI e
SANITIZADO antes de virar caminho (``re.sub(r"[^A-Za-z0-9._-]+","_", ...)``
+ rejeicao de ``..`` e de caminhos absolutos).

Cobertura:
- ``initialize`` expõe ``serverInfo.version == "0.4.0"``.
- ``_sanitize_game_id``: mantem ids seguros; rejeita traversal e absolutos.
- ``tm_lookup``: game_id com traversal/absoluto => erro (is_error True);
  game_id espacado alcanca a TM gravada com o nome sanitizado.
- ``apply_files``: sem ``i_approve_write_game_files`` RECUSA e NADA e
  gravado (hashes inalterados, sem ``.bak`` e sem manifesto); com a flag
  gera ``.bak`` byte-identico + ``applied_manifest.json``; ``restore`` sem
  a flag tambem recusa sem alterar jogo/manifesto e com a flag devolve o
  jogo byte-identico ao original (1/1); trava de raiz/continencia bloqueia
  ``game_root == PROJECT_ROOT``, igualdade e os dois sentidos de
  ``is_relative_to``; copias independentes em ``tests/`` sao permitidas.
- resources: ``scan://<jogo>/report``, ``tm://global`` e ``tm://<jogo>``
  legiveis; templates/recursos expostos.
- ``translate_chunk``: mensagens com SYSTEM_PROMPT + regra anti-colchetes e
  preservacao de {}, %s, tags; textos numerados na mesma ordem.

Usa o ``Client(mcp)`` in-memory do SDK v2 (sem subprocesso nem porta).
Arquivos temporarios ficam em tests/tmp_mcp_etapa3 (limpo ao final); TMs e
scans de teste em reports/ (gitignored) tambem sao limpos.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import uuid
from pathlib import Path

import pytest
from mcp import Client

from tm_store import TMStore  # noqa: E402

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE.parent / "mcp" / "server.py"
TMP = HERE / "tmp_mcp_etapa3"
CLEANUP_PATHS = []

# Carrega server.py por caminho (mesmo motivo de test_mcp_etapa2.py: evitar
# shadowing do pacote `mcp` instalado).
_spec = importlib.util.spec_from_file_location(
    "translation_reference.mcp.server", SERVER_PATH
)
assert _spec is not None and _spec.loader is not None
_server_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_server_module)

mcp = _server_module.mcp
PROJECT_ROOT = _server_module.PROJECT_ROOT
_sanitize_game_id = _server_module._sanitize_game_id


def _unique(prefix):
    return "%s_%s" % (prefix, uuid.uuid4().hex[:8])


def _write_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_payload(result):
    assert result.is_error is False
    return json.loads(result.content[0].text)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with Client(mcp, raise_exceptions=False) as c:
        yield c


@pytest.fixture(scope="module", autouse=True)
def _tmp_environment():
    shutil.rmtree(TMP, ignore_errors=True)
    TMP.mkdir(parents=True)
    yield
    shutil.rmtree(TMP, ignore_errors=True)
    for path in CLEANUP_PATHS:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            try:
                path.unlink()
            except OSError:
                pass
        try:  # remove o diretorio pai quando ficou vazio (reports/mcp_scan|tm)
            path.parent.rmdir()
        except OSError:
            pass


@pytest.mark.anyio
async def test_initialize_reports_server_version(client):
    """O handshake initialize expõe a versão declarada pelo servidor."""
    assert client.server_info is not None
    assert client.server_info.version == "0.4.0"


# ==========================================================================
# PRÉ-REQUISITO: sanitizacao de game_id
# ==========================================================================


def test_sanitize_game_id_unit():
    # Ids seguros permanecem identicos; caracteres estranhos viram _.
    assert _sanitize_game_id("RJ01696894") == "RJ01696894"
    assert _sanitize_game_id("Meu Jogo!") == "Meu_Jogo_"
    assert _sanitize_game_id("jogo.d'água") == "jogo.d_gua"
    # Entrada vazia => "" (sem TM por-jogo).
    assert _sanitize_game_id("") == ""
    assert _sanitize_game_id(None) == ""
    assert _sanitize_game_id("   ") == ""
    # Traversal e caminhos absolutos sao REJEITADOS (nunca viram path).
    for bad in (
        "sub/../../fora",
        "..",
        ".",
        "../x",
        "..\\x",
        "C:\\tmp\\x",
        "C:/tmp/x",
        "/abs/x",
        "\\abs\\x",
    ):
        with pytest.raises(Exception) as exc_info:
            _sanitize_game_id(bad)
        assert "game_id" in str(exc_info.value)


@pytest.mark.anyio
async def test_tm_lookup_rejects_traversal_and_absolute_game_id(client):
    result = await client.call_tool(
        "tm_lookup", {"texts": ["こんにちは"], "game_id": "sub/../../fora"}
    )
    assert result.is_error is True
    assert "traversal" in result.content[0].text.lower()

    result = await client.call_tool(
        "tm_lookup", {"texts": ["こんにちは"], "game_id": "C:/tmp/fora"}
    )
    assert result.is_error is True
    assert "absoluto" in result.content[0].text.lower()


@pytest.mark.anyio
async def test_tm_lookup_uses_sanitized_game_id(client):
    raw = "jogo com espaço %s" % uuid.uuid4().hex[:8]
    sanitized = re.sub(r"[^A-Za-z0-9._-]+", "_", raw)
    tm_path = PROJECT_ROOT / "reports" / "tm" / ("%s.jsonl" % sanitized)
    TMStore(str(tm_path)).add_many(
        [
            {
                "source": "こんにちは",
                "target": "Hello",
                "file": "Data/Script.txt",
                "item_id": "T000001",
            }
        ]
    )
    CLEANUP_PATHS.append(tm_path)

    result = await client.call_tool(
        "tm_lookup", {"texts": ["こんにちは"], "game_id": raw}
    )
    payload = _json_payload(result)
    assert payload["hits"] == [
        {
            "source": "こんにちは",
            "target": "Hello",
            "origem": "jogo:%s" % sanitized,
        }
    ]


# ==========================================================================
# apply_files / restore
# ==========================================================================


@pytest.mark.anyio
async def test_apply_files_without_flag_refuses_and_writes_nothing(client):
    game = TMP / _unique("jogo_refuse")
    out = TMP / _unique("traduzido_refuse")
    (game / "Data").mkdir(parents=True)
    (out / "Data").mkdir(parents=True)
    _write_text(game / "Data" / "Script.txt", "こんにちは、世界！\nこんばんは\n")
    _write_text(out / "Data" / "Script.txt", "Hello world!\nGood evening\n")

    before = {p: _sha256(p) for p in game.rglob("*") if p.is_file()}

    result = await client.call_tool(
        "apply_files", {"translated_dir": str(out), "game_root": str(game)}
    )
    assert result.is_error is True
    text = result.content[0].text.lower()
    assert "i_approve_write_game_files" in text
    assert "nada foi gravado" in text

    # Dry-run de verdade: nenhum byte do jogo muda e nenhum artefato nasce.
    after = {p: _sha256(p) for p in game.rglob("*") if p.is_file()}
    assert after == before
    assert not list(out.rglob("*.bak"))
    assert not (out / "applied_manifest.json").exists()


@pytest.mark.anyio
async def test_apply_files_with_flag_applies_and_restores_11(client):
    game = TMP / _unique("jogo_apply")
    out = TMP / _unique("traduzido_apply")
    (game / "Data").mkdir(parents=True)
    (out / "Data").mkdir(parents=True)
    original = "こんにちは、世界！\nこんばんは\n"
    translated = "Hello world!\nGood evening\n"
    orig_path = game / "Data" / "Script.txt"
    _write_text(orig_path, original)
    _write_text(out / "Data" / "Script.txt", translated)
    # Verdade em bytes do disco (Path.write_text traduz \n -> \r\n no Windows).
    disk_original = orig_path.read_bytes()
    before_hash = hashlib.sha256(disk_original).hexdigest()

    result = await client.call_tool(
        "apply_files",
        {
            "translated_dir": str(out),
            "game_root": str(game),
            "i_approve_write_game_files": True,
        },
    )
    payload = _json_payload(result)
    assert payload["exit_code"] == 0
    assert payload["counts"]["applied"] == 1
    assert payload["output"].startswith("Aplicados: ")

    # Jogo traduzido; .bak byte-identico ao que estava no disco.
    assert orig_path.read_text(encoding="utf-8") == translated
    bak = game / "Data" / "Script.txt.bak"
    assert bak.is_file()
    assert bak.read_bytes() == disk_original

    # Manifesto no translated_dir, com sha256_before do original.
    manifest = Path(payload["manifest"])
    assert manifest.is_file()
    assert manifest.name == "applied_manifest.json"
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    assert doc["game_root"]
    entry = doc["entries"][0]
    assert entry["file"] == "Data/Script.txt"
    assert entry["sha256_before"] == before_hash
    assert entry["bak"].endswith("Script.txt.bak")

    # restore sem gate: recusa e nao altera jogo nem manifesto.
    applied_bytes = orig_path.read_bytes()
    manifest_before_refusal = manifest.read_bytes()
    restore_refused = await client.call_tool("restore", {"manifest": str(manifest)})
    assert restore_refused.is_error is True
    refusal_text = restore_refused.content[0].text.lower()
    assert "i_approve_write_game_files" in refusal_text
    assert "nada foi gravado" in refusal_text
    assert orig_path.read_bytes() == applied_bytes
    assert manifest.read_bytes() == manifest_before_refusal

    # restore com gate: valida o backup, devolve byte-identico e registra o hash.
    restore_result = await client.call_tool(
        "restore",
        {"manifest": str(manifest), "i_approve_write_game_files": True},
    )
    restore_payload = _json_payload(restore_result)
    assert restore_payload["exit_code"] == 0
    assert restore_payload["counts"]["restored"] == 1
    assert restore_payload["counts"]["failures"] == 0
    assert restore_payload["restored"] == [
        {"file": "Data/Script.txt", "sha256_after": before_hash, "ok": True}
    ]
    assert orig_path.read_bytes() == disk_original
    assert bak.is_file()  # .bak preservado apos o restore


@pytest.mark.anyio
async def test_apply_files_trava_de_raiz(client):
    game = TMP / _unique("jogo_trava")
    (game / "Data").mkdir(parents=True)
    _write_text(game / "Data" / "Script.txt", "こんにちは")

    # game_root == raiz do projeto => bloqueado.
    result = await client.call_tool(
        "apply_files",
        {
            "translated_dir": str(game),
            "game_root": str(PROJECT_ROOT),
            "i_approve_write_game_files": True,
        },
    )
    assert result.is_error is True
    assert "trava de raiz" in result.content[0].text.lower()

    # translated_dir == game_root => bloqueado (nunca aplicar sobre si).
    result = await client.call_tool(
        "apply_files",
        {
            "translated_dir": str(game),
            "game_root": str(game),
            "i_approve_write_game_files": True,
        },
    )
    assert result.is_error is True
    text = result.content[0].text.lower()
    assert "trava de raiz" in text
    assert "propria raiz do jogo" in text

    # translated_dir dentro de game_root => bloqueado. As duas pastas ficam
    # sob tests/ para provar que a trava é por continência, não por tests/.
    translated_inside = game / "traduzido"
    translated_inside.mkdir()
    result = await client.call_tool(
        "apply_files",
        {
            "translated_dir": str(translated_inside),
            "game_root": str(game),
            "i_approve_write_game_files": True,
        },
    )
    assert result.is_error is True
    assert "dentro" in result.content[0].text.lower()

    # game_root dentro de translated_dir => bloqueado pelo segundo sentido.
    container = TMP / _unique("container_trava")
    nested_game = container / "jogo"
    (nested_game / "Data").mkdir(parents=True)
    result = await client.call_tool(
        "apply_files",
        {
            "translated_dir": str(container),
            "game_root": str(nested_game),
            "i_approve_write_game_files": True,
        },
    )
    assert result.is_error is True
    assert "dentro" in result.content[0].text.lower()


# ==========================================================================
# resources
# ==========================================================================


@pytest.mark.anyio
async def test_resources_readable(client):
    game = TMP / _unique("jogo_res")
    (game / "Data").mkdir(parents=True)
    _write_text(game / "Data" / "Script.txt", "こんにちは、リソース！\n")
    game_id = game.name  # nome ASCII do tmp: ja sanitizado

    # scan_game gera o trio; o resource le o JSONL gerado.
    scan = await client.call_tool("scan_game", {"root": str(game)})
    scan_payload = _json_payload(scan)
    assert Path(scan_payload["jsonl"]).exists()
    CLEANUP_PATHS.append(Path(scan_payload["jsonl"]).parent)

    got = await client.read_resource("scan://%s/report" % game_id)
    assert "こんにちは、リソース！" in got.contents[0].text

    # tm://global: usa o existente ou cria um temporario (nunca destruir real).
    global_tm = PROJECT_ROOT / "reports" / "tm" / "global.jsonl"
    created_global = False
    if not global_tm.is_file():
        _write_text(
            global_tm,
            '{"source":"global","target":"G","file":"_","item_id":"G1"}\n',
        )
        created_global = True
        CLEANUP_PATHS.append(global_tm)
    got = await client.read_resource("tm://global")
    if created_global:
        assert got.contents[0].text.strip()

    # tm://<jogo>: par traducao proprio legivel pelo resource.
    tm_id = _unique("tm_etapa3")
    tm_path = PROJECT_ROOT / "reports" / "tm" / ("%s.jsonl" % tm_id)
    _write_text(
        tm_path,
        '{"source":"こんにちは","target":"Hello","file":"Data/Script.txt","item_id":"T1"}\n',
    )
    CLEANUP_PATHS.append(tm_path)
    got = await client.read_resource("tm://%s" % tm_id)
    assert "こんにちは" in got.contents[0].text
    assert "Hello" in got.contents[0].text

    # Templates e recurso estatico expostos ao cliente.
    templates = {
        template.uri_template
        for template in (await client.list_resource_templates()).resource_templates
    }
    assert "scan://{jogo}/report" in templates
    assert "tm://{jogo}" in templates
    resources = {res.uri for res in (await client.list_resources()).resources}
    assert "tm://global" in resources


# ==========================================================================
# translate_chunk (prompt)
# ==========================================================================


@pytest.mark.anyio
async def test_translate_chunk_prompt_json(client):
    items = ["こんにちは", "レベル 5 {name}", "ate %s mais", "linha \\n quebrada"]
    got = await client.get_prompt(
        "translate_chunk",
        {"texts": json.dumps(items, ensure_ascii=False), "game_id": "RJ01"},
    )
    messages = got.messages
    assert len(messages) == 2

    instructions = messages[0].content.text
    assert "SISTEMA" in instructions
    assert "{}, %s" in instructions
    assert "colchetes" in instructions  # anti-colchetes (nomes proprios)
    assert "\\n" in instructions  # placeholder literal preservado nas regras
    assert "\\N" in instructions
    assert "[tags]" in instructions
    assert "<tags>" in instructions

    user = messages[1].content.text
    assert "RJ01" in user
    for index, item in enumerate(items, 1):
        assert "%d. %s" % (index, item) in user


@pytest.mark.anyio
async def test_translate_chunk_prompt_newline_texts(client):
    got = await client.get_prompt(
        "translate_chunk", {"texts": "こんにちは\nレベル 5", "game_id": ""}
    )
    user = got.messages[1].content.text
    assert "desconhecido" in user  # game_id vazio => rotulo padrao
    assert "1. こんにちは" in user
    assert "2. レベル 5" in user


@pytest.mark.anyio
async def test_translate_chunk_prompt_rejects_empty(client):
    # Chunk vazio e rejeitado (MCPError sobe ao cliente mesmo com
    # raise_exceptions=False — behavior do SDK v2 para handlers de prompt).
    with pytest.raises(Exception):
        await client.get_prompt("translate_chunk", {"texts": ""})