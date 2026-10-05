# -*- coding: utf-8 -*-
"""Parse e classificacao do resultado do ``apply`` (funcoes puras, testaveis).

Realocado de ``translation_reference/app/text_scanner_app.py``: a GUI Tkinter
foi removida do projeto (a unica interface agora e o servidor MCP em
``translation_reference/mcp/server.py``), mas estas duas funcoes nao dependem
de Tk e continuam usadas pelo fluxo de apply/restore, entando foram movidas
para ca sem alteracao de comportamento.

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""

import re

__all__ = ["parse_applied_count", "classify_apply_result"]

APPLIED_COUNT_RE = re.compile(r"^Aplicados:\s*(\d+)")


def parse_applied_count(output_lines):
    """Extrai N da linha "Aplicados: N ..." do stdout do apply; None se ausente."""
    for line in output_lines or []:
        match = APPLIED_COUNT_RE.match((line or "").strip())
        if match:
            return int(match.group(1))
    return None


def classify_apply_result(code, applied_count):
    """Classifica o resultado do apply para a UI (funcao pura, testavel).

    - "no_approval": exit 3 (sem aprovacao);
    - "error": qualquer outro codigo != 0;
    - "warning": exit 0 mas N==0 ou contagem ausente (nada confirma escrita);
    - "success": exit 0 com N > 0.
    """
    if code == 3:
        return "no_approval"
    if code != 0:
        return "error"
    if applied_count:
        return "success"
    return "warning"