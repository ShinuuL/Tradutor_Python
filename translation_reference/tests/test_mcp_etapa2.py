# -*- coding: utf-8 -*-
"""Testes do servidor MCP — ETAPA 2: tools de leitura.

Cobertura exigida pela etapa:
- ``scan_game``: modo SOMENTE leitura (hash dos arquivos do jogo antes e
  depois identicos; trio csv/jsonl/summary fora da arvore do jogo);
  ``include_ext``; rejeicao de traversal (..) e de saida caindo dentro da
  arvore varrida.
- ``tm_lookup``: hit na memoria de traducao SEM chamar LLM; origem correta.
- ``preview_pending``: classificacao low-cost SEM LLM (pendencias e lotes).
- ``validate_pair``: bloqueia placeholder quebrado e traducao vazia.

Usa o ``Client(mcp)`` in-memory do SDK v2 (sem subprocesso nem porta).
Arquivos temporarios ficam em tests/tmp_mcp_etapa2 (limpo ao final); saidas
de scan e TMs de teste em reports/ (gitignored) tambem sao limpas.
"""
import csv
import hashlib
import importlib.util
import json
import shutil
import uuid
from pathlib import Path

import pytest
from mcp import Client

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE.parent / "mcp" / "server.py"
TMP = HERE / "tmp_mcp_etapa2"
CLEANUP_PATHS = []

# Carrega server.py por caminho (mesmo motivo de test_mcp_server.py: evitar
# shadowing do pacote `mcp` instalado). O modulo insere scripts/ e scripts/lib
# no sys.path ao importar, entao os modulos do pipeline ficam disponiveis.
_spec = importlib.util.spec_from_file_location(
    "translation_reference.mcp.server", SERVER_PATH
)
assert _spec is not None and _spec.loader is not None
_server_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_server_module)

from tm_db import TranslationDB  # noqa: E402
from tm_store import TMStore  # noqa: E402

mcp = _server_module.mcp
PROJECT_ROOT = _server_module.PROJECT_ROOT


def _unique(prefix):
    return "%s_%s" % (prefix, uuid.uuid4().hex[:8])


def _write_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _hash_dir(root):
    """Mapa rel_path -> sha256 de cada arquivo (para provar modo readonly)."""
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return result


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


# ==========================================================================
# scan_game
# ==========================================================================


@pytest.mark.anyio
async def test_scan_game_is_readonly_and_writes_outside_game(client):
    game = TMP / _unique("jogo_readonly")
    data = game / "Data"
    data.mkdir(parents=True)
    _write_text(data / "Script.txt", "こんにちは、世界！\nHello world\n")
    _write_text(data / "System.json", '{"title": "タイトル", "debug": true}')

    before = _hash_dir(game)

    result = await client.call_tool("scan_game", {"root": str(game)})
    payload = _json_payload(result)

    # Modo somente leitura: nenhum byte do jogo muda.
    assert _hash_dir(game) == before

    # Trio auditavel existe e NAO cai dentro da arvore do jogo.
    csv_path = Path(payload["csv"])
    jsonl_path = Path(payload["jsonl"])
    summary_path = Path(payload["summary_md"])
    assert csv_path.exists()
    assert jsonl_path.exists()
    assert summary_path.exists()
    for path in (csv_path, jsonl_path, summary_path):
        with pytest.raises(ValueError):
            path.relative_to(game)

    # Saidas auditaveis: JSONL com o texto japonês e motivos de deteccao.
    with jsonl_path.open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    texts = {row["text"] for row in rows}
    assert "こんにちは、世界！" in texts
    assert "タイトル" in texts
    assert "Hello world" not in texts  # ingles nao entra
    assert all(row["reason"] for row in rows)
    assert all(row["item_id"].startswith("T") for row in rows)
    assert all(row["batch"].startswith("B") for row in rows)

    # CSV com mesmo conteudo (Sem BOM sigiloso: leitura utf-8-sig).
    with csv_path.open(encoding="utf-8-sig", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    assert {row["item_id"] for row in csv_rows} == {row["item_id"] for row in rows}

    counts = payload["counts"]
    assert counts["entries"] == len(rows)
    assert counts["entries"] >= 2
    assert counts["files_scanned"] >= 2
    assert counts["batches"] >= 1

    CLEANUP_PATHS.append(csv_path.parent)


@pytest.mark.anyio
async def test_scan_game_include_ext(client):
    game = TMP / _unique("jogo_js")
    js_dir = game / "www" / "js"
    js_dir.mkdir(parents=True)
    _write_text(js_dir / "plugin.js", 'const msg = {"jp": "こんにちは"};')

    # Sem include_ext: .js esta fora do conjunto padrao do extrator.
    result = await client.call_tool("scan_game", {"root": str(game)})
    assert _json_payload(result)["counts"]["entries"] == 0

    # Com include_ext="js": entra na varredura.
    result = await client.call_tool(
        "scan_game", {"root": str(game), "include_ext": "js"}
    )
    payload = _json_payload(result)
    assert payload["counts"]["entries"] >= 1
    with Path(payload["jsonl"]).open(encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]
    assert any("こんにちは" in row["text"] for row in rows)

    CLEANUP_PATHS.append(Path(payload["jsonl"]).parent)


@pytest.mark.anyio
async def test_scan_game_rejects_traversal(client):
    result = await client.call_tool("scan_game", {"root": "sub/../../fora/jogo"})
    assert result.is_error is True
    assert "traversal" in result.content[0].text.lower()


@pytest.mark.anyio
async def test_scan_game_rejects_output_inside_scanned_root(client):
    result = await client.call_tool("scan_game", {"root": str(PROJECT_ROOT)})
    assert result.is_error is True
    assert "cairia dentro" in result.content[0].text.lower()


# ==========================================================================
# tm_lookup
# ==========================================================================


@pytest.mark.anyio
async def test_tm_lookup_hit_without_llm(client):
    game_id = _unique("jogo_tm")
    tm_path = PROJECT_ROOT / "reports" / "tm" / ("%s.jsonl" % game_id)
    store = TMStore(str(tm_path))
    store.add_many(
        [
            {
                "source": "こんにちは、テスト世界",
                "target": "Hello test world",
                "file": "Data/Script.txt",
                "item_id": "T000001",
            }
        ]
    )
    CLEANUP_PATHS.append(tm_path)

    result = await client.call_tool(
        "tm_lookup",
        {
            "texts": ["こんにちは、テスト世界", "texto sem traducao"],
            "game_id": game_id,
        },
    )
    payload = _json_payload(result)

    # Hit presente, miss ausente; sem nenhum chamado a LLM (so TM).
    assert payload["hits"] == [
        {
            "source": "こんにちは、テスト世界",
            "target": "Hello test world",
            "origem": "jogo:%s" % game_id,
        }
    ]


@pytest.mark.anyio
async def test_tm_lookup_rejects_non_list(client):
    result = await client.call_tool("tm_lookup", {"texts": "nao sou lista"})
    assert result.is_error is True


@pytest.mark.anyio
async def test_tm_lookup_reads_existing_sqlite_readonly(client):
    # Cria um .sqlite REAL do pipeline (WAL + lazy seed) em reports/tm.
    sqlite_dir = PROJECT_ROOT / "reports" / "tm"
    sqlite_path = sqlite_dir / ("%s.sqlite" % _unique("jogo_db"))
    db = TranslationDB(str(sqlite_path))
    db.upsert(
        {
            "engine": "unknown",
            "game_id": sqlite_path.stem,
            "file": "Data/Script.txt",
            "source_key": "T000001",
            "original": "こんにちは、SQLiteテスト",
            "translated": "Hello from sqlite",
            "status": "tm_hit",
        }
    )
    db.close()
    CLEANUP_PATHS.append(sqlite_path)

    def snapshot():
        items = {}
        for path in sorted(sqlite_dir.rglob("*")):
            if path.is_file():
                items[str(path.relative_to(sqlite_dir))] = (
                    path.stat().st_mtime_ns,
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )
        return items

    before = snapshot()

    result = await client.call_tool(
        "tm_lookup", {"texts": ["こんにちは、SQLiteテスト", "texto sem hit"]}
    )
    payload = _json_payload(result)

    # O ramo SQLite foi exercitado (origem db) e a leitura e fiel.
    assert payload["hits"] == [
        {
            "source": "こんにちは、SQLiteテスト",
            "target": "Hello from sqlite",
            "origem": "db",
        }
    ]

    # Prova de somente leitura: nenhum arquivo criado nem modificado
    # (a abertura via URI mode=ro&immutable=1 nao cria -wal/-shm).
    after = snapshot()
    assert after == before


# ==========================================================================
# preview_pending
# ==========================================================================


@pytest.mark.anyio
async def test_preview_pending_without_llm(client):
    game = TMP / _unique("jogo_preview")
    game.mkdir(parents=True)
    _write_text(
        game / "dialogue.txt",
        "ボンジュール・ル・モンド\nテキストノーボ\nアナノテキスト\n",
    )

    scan_result = await client.call_tool("scan_game", {"root": str(game)})
    scan_payload = _json_payload(scan_result)
    jsonl_path = Path(scan_payload["jsonl"])
    CLEANUP_PATHS.append(jsonl_path.parent)

    # TM por-jogo traduz apenas a primeira linha (id = nome da pasta).
    game_id = game.name
    tm_path = PROJECT_ROOT / "reports" / "tm" / ("%s.jsonl" % game_id)
    TMStore(str(tm_path)).add_many(
        [
            {
                "source": "ボンジュール・ル・モンド",
                "target": "Bonjour le monde",
                "file": "dialogue.txt",
                "item_id": "T000001",
            }
        ]
    )
    CLEANUP_PATHS.append(tm_path)

    result = await client.call_tool(
        "preview_pending", {"scan": str(jsonl_path)}
    )
    payload = _json_payload(result)

    report = payload["low_cost_report"]
    assert report["tm_hits"] == 1
    assert report["pendencias"] == 2
    assert report["total_rows"] == 3

    pend_texts = {item["text"] for item in payload["pendencias"]}
    assert "テキストノーボ" in pend_texts
    assert "アナノテキスト" in pend_texts
    assert "ボンジュール・ル・モンド" not in pend_texts

    # Lotes cobrem exatamente as pendencias (o que o chat vai traduzir).
    assert sum(lote["total"] for lote in payload["lotes"]) == 2
    todas_pendentes = [
        item_id for lote in payload["lotes"] for item_id in lote["itens"]
    ]
    assert todas_pendentes == [item["item_id"] for item in payload["pendencias"]]


@pytest.mark.anyio
async def test_preview_pending_rejects_missing_scan(client):
    result = await client.call_tool(
        "preview_pending", {"scan": str(TMP / "nao_existe.jsonl")}
    )
    assert result.is_error is True


# ==========================================================================
# validate_pair
# ==========================================================================


@pytest.mark.anyio
async def test_validate_pair_ok_preserves_placeholders(client):
    result = await client.call_tool(
        "validate_pair",
        {
            "source": "こんにちは、{name}さん[p]\\n",
            "translated": "Hello, {name}[p]\\n",
        },
    )
    payload = _json_payload(result)
    assert payload["ok"] is True
    assert payload["errors"] == []


@pytest.mark.anyio
async def test_validate_pair_blocks_broken_placeholder(client):
    result = await client.call_tool(
        "validate_pair",
        {
            "source": "こんにちは、{name}さん[p]\\n",
            "translated": "Hello\\n",
        },
    )
    payload = _json_payload(result)
    assert payload["ok"] is False
    assert any("{name}" in error or "chaves" in error for error in payload["errors"])
    assert any("[p]" in error or "tag" in error for error in payload["errors"])


@pytest.mark.anyio
async def test_validate_pair_blocks_empty_translation(client):
    result = await client.call_tool(
        "validate_pair",
        {"source": "こんにちは", "translated": "   "},
    )
    payload = _json_payload(result)
    assert payload["ok"] is False
    assert any("vazia" in error for error in payload["errors"])


# ==========================================================================
# regressao ETAPA 1
# ==========================================================================


@pytest.mark.anyio
async def test_etapa1_status_tools_still_work(client):
    result = await client.call_tool("ping", {})
    assert result.is_error is False
    assert result.content[0].text == "pong"

    status = await client.call_tool("mcp_status", {})
    assert status.is_error is False
    assert "TradutorDGames" in status.content[0].text
    assert "0.4.0" in status.content[0].text
