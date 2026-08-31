# Task 11 — Integracao, persistencia e contratos ponta a ponta

## Autoridade e pre-requisitos

- Requer Tasks 7–10 e a Fase 7 Python implementadas e revisadas.
- Usa workers falsos e fixtures; nao executa apply contra jogo real.
- Dados persistentes respeitam os paths definidos pelo backend Rust.

## Objetivo

Provar o fluxo completo React -> Tauri -> worker Python e entregar persistencia
recuperavel de preferencias, projetos, memoria, historico e execucoes parciais.

## Persistencia

Em `%LOCALAPPDATA%\\TradutorDGames` ficam configuracoes, logs, memoria SQLite,
TM global e indice/historico de projetos. Em Documents ficam projetos,
relatorios, traducoes e manifestos. Nenhum dado persistente fica ao lado do
executavel instalado.

Persistem somente valores seguros e reutilizaveis: ultima pasta de relatorio,
modelo/URL local, preset, limites, modo, projeto recente, artefatos registrados
e estado terminal dos jobs. Tokens de confirmacao, flags destrutivas e segredos
nao persistem. Caminhos sao revalidados no Rust ao reabrir.

Um job interrompido na inicializacao seguinte aparece como interrompido, com
link apenas para artefatos ainda validos. O sistema nunca retoma apply
automaticamente e nunca apaga saida parcial.

## Contratos ponta a ponta

Um worker falso deterministico emite progresso, log, stderr, artefato, resumo,
linha malformada, cancelamento e codigos de saida. O teste Rust comprova parser,
supervisor, validacao de artefato e `JobOutcome`.

Um teste React com IPC falso executa Preparar -> scan -> Traduzir sem tokens ->
`needs_review` -> Revisar -> resumo de Apply. Ele prova preservacao de valores,
mudanca de etapas, filtros, retry e ausencia de parametros livres.

Testes Python invocam scanner e todos os modos com `--events-jsonl`, validam o
schema v1 e preservam stdout/codigos legados.

## Desempenho e experiencia da Fase 8

- TM por jogo consulta antes da global, sem chamada ao motor quando houver hit.
- Historico e filtros carregam de forma paginada; a UI nao bloqueia com relatorio
  grande.
- Progresso calcula taxa e ETA somente apos amostra suficiente; ETA desconhecida
  e rotulada, nunca inventada.
- Previa e retry atuam somente nos itens selecionados e mantem auditoria.
- Falha do Ollama permite continuar no modo sem tokens ou tentar novamente.

## Testes e criterios de aceite

- Teste Rust cobre todos os eventos e saidas do worker falso.
- Teste React cobre o fluxo completo e recarregamento de preferencia/historico.
- Testes Python cobrem adapters, TranslationDB, validators e eventos JSONL.
- Testes de persistencia provam que confirmacoes destrutivas nao sobrevivem ao
  reinicio e que paths adulterados sao recusados.
- Suites completas Python, Rust, Clippy, React, lint e build terminam verdes.
- Nenhum teste escreve fora de fixtures/paths gerenciados do projeto.

## Fora de escopo

Gerar, instalar e validar o NSIS pertence a Task 12.
