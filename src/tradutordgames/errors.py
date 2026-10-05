# -*- coding: utf-8 -*-
"""Erro de traducao compartilhado pelo CLI e pelo servidor MCP.

Realocado de ``translation_engine.py``: ``TranslationError`` cobre rede, HTTP e
resposta invalida de traducao, entao foi trazido para ca junto com o motor
(``tradutordgames.llm_engine``, ``OpenAICompatEngine``) e continua referenciado
por ``tradutordgames.pipeline`` e pelos testes.

Mensagens em pt-BR sem acento (ASCII puro) para nao quebrar logs/CSV no
Windows.
"""


class TranslationError(Exception):
    """Erro de rede, HTTP ou resposta invalida durante a traducao."""


__all__ = ["TranslationError"]