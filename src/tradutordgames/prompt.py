# -*- coding: utf-8 -*-
"""Prompt do sistema e notas curtas de falha da traducao automatica.

Realocado de ``translation_engine.py``: o texto deixou de morar dentro do
cliente do motor e virou o prompt do servidor MCP
(``tradutordgames.mcp_server.server``), que o compartilha com o pipeline. O
MOTOR em si nao foi removido — ele foi renomeado para
``tradutordgames.llm_engine`` (``OpenAICompatEngine``) e continua vivo enquanto
o CLI o usa; sai do projeto quando o CLI deixar de depender dele.

As constantes sobrevivem aqui como fonte unica do contrato de traducao:
preservar placeholders, markup e tags; uma traducao por linha, na mesma ordem.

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
NOTE_TRUNCATED = "resposta truncada pelo limite de tokens"

#: Placeholders visiveis no MSG.PAK do Sunburst (``{BR}`` quebra de linha,
#: ``{0xXXXX}`` codigo de controle/nome do jogador).
NDS_PLACEHOLDERS = ("{BR}", "{0xXXXX}", "{}", "%s", "%d")

#: Marcador de linha que nao e japones: o motor devolve ``SKIP`` e a linha
#: fica em japones de proposito (mesmo status ``skip`` do mapa).
SKIP_MARKER = "SKIP"


def build_system_prompt(dst_lang="pt-BR", glossary=None, allow_skip=True):
    """Prompt de sistema PT-BR para traducao do MSG.PAK do Sunburst.

    Derivado de ``SYSTEM_PROMPT`` (que continua sendo o contrato EN usado
    pelo CLI/MCP), mas com as regras que o fluxo NDS precisa:

    - japones -> ``dst_lang`` (padrao ``pt-BR``);
    - placeholders e tags preservados EXATAMENTE (``{BR}``, ``{0xXXXX}``,
      ``{}``, ``%s``, ``%d``);
    - linha curta o bastante para a caixa de texto do NDS;
    - saida somente das traducoes numeradas, uma por linha, na ordem;
    - ``SKIP`` quando a linha nao for japones (nome proprio, numero, tag),
      se ``allow_skip``;
    - glossario ``origem = traducao`` no proprio prompt, com instrucao de
      consistencia.

    ``glossary`` aceita um mapeamento ``origem -> traducao`` ou uma sequencia
    de pares ``(origem, traducao)``. Texto do prompt em ingles, como o
    ``SYSTEM_PROMPT`` (contrato com o modelo).
    """
    lines = [
        "You are a game translator working on a Nintendo DS game.",
        "Translate Japanese to %s." % dst_lang,
        "Preserve ALL placeholders, markup and tags exactly as they appear "
        "(%s). Do NOT translate or reorder them." % ", ".join(NDS_PLACEHOLDERS),
        "Keep each line short enough for the NDS text box (about 24 "
        "characters). Break long sentences with {BR} only where the source "
        "already has {BR}.",
        "Do NOT add or remove {BR}; the number of {BR} must match the source.",
        "Output ONLY the numbered translations, one per line, in the same "
        "order as the input (1. translation, 2. translation, ...).",
        "Do NOT add explanations, notes, quotes or code blocks.",
    ]
    if allow_skip:
        lines.append(
            "If a line is not Japanese (proper noun, number, symbol or tag "
            "only) reply exactly %s for that line." % SKIP_MARKER
        )
    pairs = _glossary_pairs(glossary)
    if pairs:
        lines.append(
            "Glossary (source = translation). Use these translations "
            "consistently and never translate the names:"
        )
        lines.extend("%s = %s" % pair for pair in pairs)
    return "\n".join(lines)


def _glossary_pairs(glossary):
    """Normaliza o glossario em uma lista de pares ``(origem, traducao)``."""
    if not glossary:
        return []
    if hasattr(glossary, "items"):
        items = list(glossary.items())
    else:
        items = list(glossary)
    pairs = []
    for item in items:
        if isinstance(item, str):
            source, separator, target = item.partition("=")
            if not separator:
                continue
            pair = (source.strip(), target.strip())
        else:
            try:
                source, target = item
            except (TypeError, ValueError):
                continue
            pair = (str(source).strip(), str(target).strip())
        if pair[0] and pair[1]:
            pairs.append(pair)
    return pairs


__all__ = [
    "SYSTEM_PROMPT",
    "NOTE_DIVERGENT",
    "NOTE_UNAVAILABLE",
    "NOTE_TRUNCATED",
    "NDS_PLACEHOLDERS",
    "SKIP_MARKER",
    "build_system_prompt",
]
