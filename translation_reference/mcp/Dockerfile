# TradutorDGames — servidor MCP (stdio) em container.
#
# Contexto de build: raiz do repositório (não o diretório deste arquivo).
#
#   docker build -t tradutordgames-mcp -f translation_reference/mcp/Dockerfile .
#
# Run (stdio — o cliente MCP conversa pelo stdin/stdout do container):
#
#   docker run -i --rm -v ${PWD}/reports:/app/reports tradutordgames-mcp
#
# Os relatórios de scan (reports/mcp_scan/...) são gravados dentro do
# container em /app/reports; o volume monta essa pasta no host para os
# relatórios persistirem.

FROM python:3.14-slim

WORKDIR /app

# server.py resolve a raiz do projeto como 3 níveis acima do próprio arquivo:
# /app/translation_reference/mcp/server.py -> /app. Os scripts do pipeline
# ficam em /app/translation_reference/scripts (+ lib/) e as saídas do scan
# caem em /app/reports (volume no host).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# Copia apenas o necessário do contexto (raiz do repo): o servidor MCP e os
# módulos do pipeline (scripts + lib) — todos stdlib, sem outras dependências
# além do SDK MCP (ver requirements-mcp.txt).
#
# O contexto é a raiz do repositório; o arquivo Dockerfile.dockerignore (no
# mesmo diretório deste Dockerfile) exclui .venv/reports/desktop/VCS/__pycache__
# do que é enviado ao daemon — convenção BuildKit lida automaticamente quando
# o build usa `-f <caminho>/Dockerfile` (Docker 19.03+; BuildKit é o builder
# padrão do Docker atual).
COPY translation_reference/mcp/ /app/translation_reference/mcp/
COPY translation_reference/scripts/ /app/translation_reference/scripts/

# Estrutura de saída do scan + SDK MCP v2 (cli incluso, mesmo pin do
# requirements-mcp.txt: mcp[cli]>=2.2.0,<3).
#
# Reforço: o find abaixo remove qualquer __pycache__ que venha junto dos COPY
# (os padrões *.pyc/__pycache__/ já estão no Dockerfile.dockerignore).
RUN mkdir -p /app/reports \
    && find /app/translation_reference -type d -name __pycache__ -prune -exec rm -rf {} + \
    && pip install --no-cache-dir "mcp[cli]>=2.2.0,<3"

# Transporte padrão do servidor: stdio (mcp.run()). O `-i` do docker run
# mantém o stdin aberto para o cliente MCP (IDE/agente).
CMD ["python", "translation_reference/mcp/server.py"]