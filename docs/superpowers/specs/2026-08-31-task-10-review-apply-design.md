# Task 10 — Revisar, Aplicar e Restaurar

## Autoridade e pre-requisitos

- Requer Tasks 7–9 concluidas e os contratos seguros da Task 6.
- Consome somente IDs de artefato registrados e tokens opacos de confirmacao.
- Apply real em jogo continua proibido nos testes e no smoke automatizado.

## Objetivo

Entregar revisao paginada e filtravel, retry de itens problemáticos e o fluxo
de apply/restore com confirmacao dupla, resumo selado e foco acessivel.

## Etapa Revisar

A tela apresenta contadores de `tm_hit`, `llm`, `pending`, `needs_review`,
`failed` e estados economicos. Filtro por status, ordenacao e paginacao sao
executados pelo comando Rust `load_review`; o frontend nao recebe caminho
arbitrario nem carrega CSV diretamente.

A tabela usa TanStack Table como modelo headless e HTML semantico. Colunas:
status, arquivo/linha, origem, traducao e notas. A tabela pode rolar nos dois
eixos como excecao de dados, mas headers, foco e controles de pagina permanecem
visiveis. Retry opera apenas em `failed` e `needs_review` selecionados.

`open_artifact` recebe somente `artifactId` registrado. Previa mostra conteudo
autorizado e nunca transforma texto do relatorio em HTML executavel.

## Etapa Aplicar

`prepare_apply` devolve origem, destino, manifesto, hashes e arquivos afetados.
O primeiro dialogo revisa esse resumo. O segundo repete o destino e consome
`confirmationToken + summaryHash`. Somente `confirm_apply` cria o token opaco
de autorizacao usado uma vez por `apply_translation`.

Qualquer mudanca de destino, manifesto ou bytes invalida a confirmacao. O
frontend nunca conhece ou envia a flag Python de aprovacao. A acao Aplicar fica
visualmente separada de Restaurar e usa rotulos explicitos.

Restore resolve apenas o ultimo manifesto registrado ou um ID autorizado,
mostra `RestoreSummary`, exige as mesmas duas confirmacoes e chama
`restore_backup` com token de uso unico.

## Acessibilidade e erros

- Dialogos prendem foco, fecham por Escape ate o envio da confirmacao e
  devolvem foco ao gatilho; depois do spawn, o estado do job fica na tela.
- Resumo e alertas usam texto/icone alem de cor; listas longas sao navegaveis.
- Falha de validacao nao fecha o dialogo nem perde selecao; informa arquivo,
  regra e proxima acao sem expor comando interno.
- Cancelamento ou falha preserva manifesto/backup/artefato parcial auditavel.

## Testes e criterios de aceite

- Revisar cobre contadores, filtros, ordenacao numerica de linha, pagina e retry.
- Testes comprovam que caminhos nao entram em `open_artifact`.
- Apply cobre dois dialogos, token opaco, uso unico e invalidacao por mudanca.
- Testes comprovam que o payload frontend nao contem flag de escrita.
- Restore cobre resumo, confirmacao, ultimo manifesto e erro sem manifesto.
- Testes usam apenas fixtures temporarias; nenhum arquivo de jogo real muda.
- React, build, lint, Rust e testes Python de apply/restore terminam verdes.

## Fora de escopo

Historico persistente entre reinicios, fluxo ponta a ponta e instalador NSIS
pertencem as Tasks 11 e 12.
