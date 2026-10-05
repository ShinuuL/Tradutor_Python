# -*- coding: utf-8 -*-
"""Erro de traducao compartilhado pelo CLI e pelo servidor MCP.

Realocado de ``translation_reference/scripts/lib/translation_engine.py``: o
cliente do motor LLM local (Ollama/OpenAI-compat) foi removido do projeto,
mas ``TranslationError`` cobre rede, HTTP e resposta invalida de traducao e
continua referenciado por ``translate_game_text.py`` e pelos testes.

Mensagens em pt-BR sem acento (ASCII puro) para nao quebrar logs/CSV no
Windows.
"""


class TranslationError(Exception):
    """Erro de rede, HTTP ou resposta invalida durante a traducao."""


__all__ = ["TranslationError"]