# -*- coding: utf-8 -*-
"""Parse e classificacao do resultado do ``apply`` (funcoes puras, testaveis).

Resgatado da GUI Tkinter removida (``app/text_scanner_app.py``): estas funcoes
nao dependem de Tk, entao foram preservadas para nao perder o mapeamento
exit-code -> rotulo (``0`` ok, ``3`` sem aprovacao) e o contrato coberto pelo
teste.

ATENCAO: hoje NAO existe chamador em producao — o fluxo de apply/restore real
(pipeline + servidor MCP) le o exit-code direto, sem passar por aqui. O unico
consumidor e ``tests/test_apply_result_parsing.py``. Decisao pendente para a
Etapa 4: virar utilitario do MCP ou sair do projeto.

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