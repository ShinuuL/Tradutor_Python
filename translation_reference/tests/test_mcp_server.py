"""Testes do servidor MCP (ETAPA 1).

Usa o Client(mcp) in-memory do SDK — padrão da documentação oficial:
https://py.sdk.modelcontextprotocol.io/v2/get-started/testing
"""

import importlib.util
from pathlib import Path

import pytest
from mcp import Client

HERE = Path(__file__).resolve().parent
SERVER_PATH = HERE.parent / "mcp" / "server.py"

# Carrega server.py por caminho: a pasta translation_reference/mcp tem o mesmo
# nome do pacote `mcp` instalado, então não inserimos esse diretório no
# sys.path (evita shadowing do SDK oficial).
_spec = importlib.util.spec_from_file_location(
    "translation_reference.mcp.server", SERVER_PATH
)
assert _spec is not None and _spec.loader is not None
_server_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_server_module)

mcp = _server_module.mcp


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with Client(mcp, raise_exceptions=True) as c:
        yield c


@pytest.mark.anyio
async def test_ping(client: Client):
    result = await client.call_tool("ping", {})

    assert result.is_error is False
    assert result.content[0].text == "pong"


@pytest.mark.anyio
async def test_mcp_status(client: Client):
    result = await client.call_tool("mcp_status", {})

    assert result.is_error is False
    text = result.content[0].text
    assert "TradutorDGames" in text
    assert "mcp_package_version" in text