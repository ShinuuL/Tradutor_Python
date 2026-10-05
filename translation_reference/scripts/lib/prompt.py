# -*- coding: utf-8 -*-
"""Prompt do sistema e notas curtas de falha da traducao automatica.

Realocado de ``translation_reference/scripts/lib/translation_engine.py``: o
motor LLM local (Ollama/OpenAI-compat, ``OpenAICompatEngine``) foi removido
do projeto e este texto virou o prompt do servidor MCP
(``translation_reference/mcp/server.py``). As constantes sobrevivem aqui
como fonte unica do contrato de traducao: preservar placeholders, markup e
tags; uma traducao por linha, na mesma ordem.

Somente biblioteca padrao. Texto do prompt em ingles (contrato com o modelo).
"""

SYSTEM_PROMPT = (
    "You are a game translator. Translate Japanese to English. "
    "Preserve ALL placeholders, markup and tags exactly "
    "({}, %s, %d, \\n, [tags], <tags>, \\N). "
    "Do NOT wrap proper nouns in square brackets. "
    "Render names in romaji/English without any brackets. "
    "Output ONLY the translations, one per line, same order."
)

# Notas curtas de falha individual do modo resiliente (entram no CSV).
NOTE_DIVERGENT = "chunk divergente apos subdivisao"
NOTE_UNAVAILABLE = "motor de traducao indisponivel"

__all__ = ["SYSTEM_PROMPT", "NOTE_DIVERGENT", "NOTE_UNAVAILABLE"]