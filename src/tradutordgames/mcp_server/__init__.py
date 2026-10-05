# -*- coding: utf-8 -*-
"""Servidor MCP (stdio) do TradutorDGames — a interface unica do projeto.

O subpacote chama-se ``mcp_server`` (e nao ``mcp``) de proposito: um pacote
local chamado ``mcp`` sombrearia o SDK oficial instalado e quebraria o
import dele. daqui o servidor e sempre importado por
``tradutordgames.mcp_server.server``.
"""

__all__ = []