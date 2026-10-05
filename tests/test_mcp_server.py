"""Testes do servidor MCP (ETAPA 1).

Usa o Client(mcp) in-memory do SDK — padrão da documentação oficial:
https://py.sdk.modelcontextprotocol.io/v2/get-started/testing

O servidor e importado pelo namespace normal do pacote
(``tradutordgames.mcp_server.server``): o subpacote chama-se ``mcp_server`` e
nao ``mcp``, entao nao ha shadowing do SDK oficial nem bootstrap por caminho.
"""

import pytest
from mcp import Client

from tradutordgames.mcp_server.server import mcp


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