# Task 9 — Preparar e Traduzir

## Autoridade e pre-requisitos

- Requer Tasks 7 e 8 concluidas.
- Consome os comandos tipados `start_scan`, `start_translation`, `start_retry`,
  `start_no_tokens`, `start_low_cost` e `cancel_job`.
- A Fase 7 Python (`2026-08-30-phase-7-python-integration-design.md`) precisa
  estar implementada para declarar adapters e memoria SQLite entregues; a UI
  sozinha nao satisfaz esse requisito.

## Objetivo

Entregar as etapas Preparar e Traduzir completas, incluindo scanner somente
leitura, selecao/deteccao dos seis adapters, TM global/por jogo e os modos
completo, sem tokens e baixo custo.

## Etapa Preparar

O usuario seleciona uma ou mais pastas de jogo e um destino gerenciado para o
relatorio. A interface exibe aviso persistente de que a varredura nao modifica
arquivos do jogo. Selecao de caminhos usa o plugin Dialog; o frontend nunca
monta comandos ou acessa o sistema de arquivos diretamente.

Opcoes avancadas ficam recolhidas: extensoes, tamanho maximo, contexto, lote,
deduplicacao e protecao de plugins. Presets rapido, completo, textos jogaveis e
auditoria tecnica apenas preenchem esses campos; os valores continuam visiveis
e editaveis antes de iniciar.

O resultado mostra engine detectada, adapter usado, metadata diagnostica e o
artefato JSONL. Engine desconhecida vira fallback explicito, nao erro falso.

## Etapa Traduzir

Um `radiogroup` oferece tres modos:

- Completa: usa memoria e motor local para itens ainda pendentes.
- Sem tokens: usa somente memoria/glossario e lista as pendencias.
- Baixo custo: reutiliza memoria e envia somente itens selecionados pelo limite.

Cada opcao possui uma mini descricao sempre compreensivel e um
`InfoTooltip` acionavel por hover, foco e Escape. O modo sem tokens nao mostra
campos de Ollama. Baixo custo mostra threshold, lote, modelo e URL. Todos os
modos mostram TM por jogo/global e engine quando aplicavel.

## Estado e fluxo

Formularios vivem no `WorkflowProvider` e preservam valores ao navegar entre
etapas. Um job ativo impede envio duplicado, habilita cancelar e consome os
eventos `started`, `progress`, `artifact`, `summary`, `error`, `log` e
`finished`. `needs_review` direciona para Revisar; falha deixa a tela
recuperavel e preserva artefatos parciais.

## Validacao e seguranca

- Pastas, JSONL, limites e tamanhos sao validados no frontend para orientacao e
  novamente no Rust como autoridade.
- Nenhuma API generica de shell, executavel ou `Vec<String>` entra no frontend.
- Scan e testes usam fixtures/diretorios temporarios e nunca escrevem em jogo.
- TM e configuracao persistente ficam sob `%LOCALAPPDATA%\\TradutorDGames`;
  relatorios/projetos ficam no escopo gerenciado de Documents.

## Testes e criterios de aceite

- Preparar cobre caminhos obrigatorios, presets, opcoes avancadas, inicio,
  cancelamento e progresso.
- Traduzir cobre os tres modos, campos condicionais e descricao por hover/foco.
- Testes provam que sem tokens nao envia configuracao de Ollama e que baixo
  custo envia threshold validado.
- Testes provam selecao/deteccao dos seis adapters e fallback desconhecido.
- Testes provam TM jogo -> global e manutencao dos valores ao trocar de etapa.
- Suite React, build e lint terminam sem warnings; os contratos Rust/Python
  focais permanecem verdes.

## Fora de escopo

Tabela completa de revisao, confirmacao destrutiva, persistencia historica e
release NSIS pertencem as Tasks 10–12.
