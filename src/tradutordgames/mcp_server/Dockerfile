# TradutorDGames — servidor MCP (stdio) em container.
#
# Contexto de build: raiz do repositório (não o diretório deste arquivo).
#
#   docker build -t tradutordgames-mcp -f src/tradutordgames/mcp_server/Dockerfile .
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

# O servidor é um pacote instalável (src/ layout). É instalado em MODO
# EDITÁVEL de propósito: server.py deriva PROJECT_ROOT de
# Path(__file__).parents[3] e com a instalação editável o arquivo continua em
# /app/src/tradutordgames/mcp_server/server.py, então parents[3] == /app —
# o que mantém a trava "game_root nunca pode ser a raiz do projeto" e faz as
# saídas de scan/TM caírem em /app/reports (o volume no host). Uma instalação
# não-editável moveria o arquivo para site-packages e quebraria essa derivação.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# Copia apenas o necessário do contexto (raiz do repo): os metadados do pacote
# e o código em src/. O núcleo do pipeline é stdlib; a única dependência de
# terceiros é o SDK MCP (mesmo pin de pyproject.toml: mcp[cli]>=2.2.0,<3).
#
# O contexto é a raiz do repositório; o Dockerfile.dockerignore (no mesmo
# diretório deste Dockerfile) exclui .venv/reports/VCS/__pycache__ do que é
# enviado ao daemon — convenção BuildKit lida automaticamente quando o build
# usa `-f <caminho>/Dockerfile` (Docker 19.03+; BuildKit é o builder padrão do
# Docker atual).
COPY pyproject.toml /app/
COPY src/ /app/src/

# Reforço: o find abaixo remove qualquer __pycache__ que venha junto do COPY
# (os padrões *.pyc/__pycache__/ já estão no Dockerfile.dockerignore).
RUN mkdir -p /app/reports \
    && find /app/src -type d -name __pycache__ -prune -exec rm -rf {} + \
    && pip install --no-cache-dir -e .

# Transporte padrão do servidor: stdio (main() -> mcp.run()). O `-i` do
# docker run mantém o stdin aberto para o cliente MCP (IDE/agente).
CMD ["tradutordgames-mcp"]