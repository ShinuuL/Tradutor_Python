# Task 8 — Shell Fluent Night acessivel

## Autoridade e pre-requisitos

- Especificacao principal: `2026-08-28-tauri-react-python-sidecars-design.md`.
- Identidade existente: `2026-08-26-fluent-night-ui-design.md`.
- Requer a Task 7 nos commits `52b96b2` e `b7dc74b`.
- Plataforma alvo: Windows 11 x64, WebView2 e Tauri 2.

## Objetivo

Construir o shell visual definitivo de quatro etapas — Preparar, Traduzir,
Revisar e Aplicar — e os componentes acessiveis compartilhados, sem conectar
ainda formularios completos ou executar workers Python.

## Direcao visual

A identidade Fluent Night permanece: superficies azul-grafite, hierarquia
clara, Segoe UI para interface e Cascadia Code para logs e caminhos. A marca
visual e uma trilha tecnica de processamento: as quatro etapas formam um fluxo
continuo com texto, icone e conector, sem depender apenas de cor.

Tokens concretos continuam vindo da especificacao Fluent Night. A implementacao
centraliza cores, espacamento de 4 px, raios, tipografia, foco e motion em CSS;
componentes nao incluem hex ou tempos de animacao avulsos.

## Estrutura

```text
AppShell
├── skip link
├── header: identidade + estado global
├── StageNavigation: quatro etapas
├── main: conteudo da etapa ativa
├── ActivityBar: job, progresso e ETA reservado
└── LogPanel: atividade tecnica recolhivel
```

`AppShell` consome `WorkflowProvider`/`useWorkflow`. A navegacao representa
`blocked`, `ready`, `running`, `completed`, `attention` e `error`. Etapa
bloqueada nao pode ser ativada; voltar a uma etapa anterior preserva o estado.

## Componentes obrigatorios

- `StageNavigation`: `nav` rotulado, ordem fixa e `aria-current="step"`.
- `StatusBanner`: texto, icone e variante; nunca somente cor.
- `InfoTooltip`: Radix Tooltip, aberto por hover e foco, hoverable, persistente
  enquanto valido e dispensavel por Escape.
- `ConfirmDialog`: Radix Dialog, titulo/descricao, foco preso e restaurado.
- `JobProgress`: `progress` nativo quando houver total e estado textual quando
  o total for desconhecido.
- `ActivityBar`: operacao, estado, contadores e acao de cancelamento.
- `LogPanel`: `role="log"` com `aria-live="polite"`, fonte monoespacada e
  scroll proprio; erros terminais aparecem separadamente em `role="alert"`.

## Acessibilidade e layout

- Texto normal tem contraste minimo 4.5:1; bordas, foco e icones funcionais,
  3:1; o resultado medido fica documentado junto dos tokens.
- `:focus-visible` usa indicador de pelo menos 2 px, offset de 2 px e aparece
  sem animacao. Nenhum `outline: none` sem substituto.
- Todos os controles funcionam por teclado; Tab segue a ordem visual e Escape
  fecha tooltip/dialogo. O dialogo devolve foco ao gatilho.
- Controles interativos usam alvo recomendado de 44 x 44 px e espacamento
  suficiente; rotulos de botoes nao quebram linha.
- `prefers-reduced-motion: reduce` elimina movimento nao essencial.
- A janela reflowa sob zoom de 200%; tabelas e logs podem ter scroll interno,
  mas texto ou acoes nao podem ser cortados.

## Estados e erros

O shell permanece utilizavel quando nao existe projeto, quando um job falha ou
quando o sidecar esta indisponivel. Erros dizem o que ocorreu e a proxima acao;
logs tecnicos ficam no painel e nao substituem a mensagem compreensivel.

## Testes e criterios de aceite

- Testing Library comprova landmarks, skip link, ordem e estado das etapas.
- Testes comprovam tooltip por hover/foco/Escape e dialogo com foco restaurado.
- Testes comprovam estados com texto/icone e cancelamento somente durante job.
- Build, lint e toda a suite React terminam sem warnings.
- Auditoria registra contrastes dos tokens e verifica reduced motion.
- Nenhum teste inicia sidecar ou escreve em pasta de jogo.

## Fora de escopo

Formularios completos, tabela de revisao, apply/restore real, persistencia e
empacotamento NSIS pertencem as Tasks 9–12.
