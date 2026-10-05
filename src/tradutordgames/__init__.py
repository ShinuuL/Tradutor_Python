# -*- coding: utf-8 -*-
"""TradutorDGames — varredura de pastas de jogos e extracao de textos.

Interface unica do projeto: o servidor MCP em ``tradutordgames.mcp_server``
(stdio), dirigido por um chat de IA. Este pacote expoe o nucleo do pipeline
(scanner, appliers, adapters, validators, memoria de traducao) que o servidor
embrulha por import — nao ha logica de negocio duplicada aqui.

O nucleo do pipeline e SOMENTE biblioteca padrao do Python. A unica dependencia
de terceiros do produto e o SDK ``mcp``, importado apenas por
``tradutordgames.mcp_server.server``.

Nomes de modulo propositalmente genericos (``errors``, ``prompt``, ``verify``,
``coverage``, ``events``, ``tm_db``...) vivem sob o namespace ``tradutordgames``,
entao nao sombreiam nada da biblioteca padrao nem do SDK ``mcp``: importe
sempre pelo caminho completo (``from tradutordgames.errors import ...``).
"""

__version__ = "0.4.0"

__all__ = ["__version__"]