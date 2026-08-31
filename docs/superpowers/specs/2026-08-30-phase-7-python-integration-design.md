# Fase 7 — Integracao de adapters, memoria e validacao

## Objetivo

Transformar os componentes Python ja existentes da Fase 7 em partes ativas do
pipeline, sem quebrar os CLIs, os JSONL existentes, o scanner somente leitura
ou o fallback Tkinter.

## Limites e compatibilidade

- O suporte continua restrito aos seis adapters registrados: Ren'Py, Tyrano,
  Godot, RPG Maker VX/Ace, Kirikiri e Wolf RPG.
- Nenhuma etapa de scan, deteccao, extracao ou memoria escreve no diretorio de
  jogo. Apply continua protegido pela confirmacao dupla, backup e manifesto da
  Task 6.
- Os formatos e argumentos atuais dos CLIs continuam validos. Novas opcoes sao
  opt-in ou recebem valores padrao compativeis.
- `TMStore` e JSONL continuam sendo produzidos e aceitos como formatos de
  intercambio e auditoria. Eles nao sao removidos.
- O banco persistente fica em `%LOCALAPPDATA%\\TradutorDGames\\memory\\tm.sqlite`
  quando invocado pelo Tauri; os CLIs independentes mantem caminhos explicitos
  ou derivados do diretorio de relatorio para nao alterar projetos existentes.

## Arquitetura escolhida

O `TranslationDB` SQLite passa a ser o indice canonico de memoria persistente.
Uma camada fina de repositorio faz a ponte entre o indice e as fontes JSONL
existentes: primeiro procura uma traducao valida no escopo do jogo e depois no
escopo global; ao importar ou produzir uma traducao atualiza o banco e grava o
JSONL de auditoria. Assim, uma execucao interrompida continua auditavel e o
uso direto dos CLIs continua compativel.

O scanner chama `detect_engine(game_root)` uma vez. Havendo adapter, coleta os
`TextEntry` dele e usa `filter_by_engine` para substituir somente a lista de
linhas que sera escrita no JSONL; se nao houver deteccao ou extracao, preserva
o resultado regex atual. O JSONL inclui `engine` e metadados diagnosticos sem
remover campos atuais.

Antes de um patch/pacote ser disponibilizado para apply, o pipeline determina
o validator pelo engine. O validator recebe pares original/traducao e falha de
forma explicita em markup, placeholders ou regras especificas invalidas.
Kirikiri e Wolf passam a ter validators dedicados. A falha gera relatorio de
revisao e impede a criacao do artefato aplicavel; nunca corrige silenciosamente
texto do jogo.

## Fluxo de dados

```text
game root --detect_engine--> adapter opcional --extract/filter--> scan JSONL
scan JSONL --TM repository--> TranslationDB (game -> global) + JSONL audit
traducao/retry/no-tokens/low-cost --validator(engine)--> report ou pacote selado
pacote selado --Task 6 confirmation--> apply/restore existente
```

## Componentes e interfaces

### Selecionador de adapter

Uma funcao compartilhada recebe `game_root` e `scanner_rows`, devolvendo as
linhas finais, o nome do engine opcional e metadata serializavel. Ela captura
falhas internas de adapter como diagnostico e usa o fallback regex; nao esconde
erro de caminho invalido do CLI. O scanner grava `engine: null` quando nenhum
adapter for reconhecido.

### Repositorio de memoria

Uma API pequena, consumida pelos modos complete, retry, no-tokens e low-cost,
recebe `game_id`, `engine`, texto original e identidade da linha. Ela expõe:

- `lookup`: hit por jogo antes do hit global, somente para entradas traduzidas;
- `record`: registra status e traducao no SQLite e mantem o JSONL de auditoria;
- `seed`: importa TM JSONL existente somente quando nao houver registro
  equivalente, de modo idempotente.

O `game_id` e derivado de caminho canonico, nao somente do nome de pasta, para
evitar colisao entre jogos. Escritas SQLite usam transacao curta e WAL; JSONL
permanece append-only sob lock do processo ja existente.

### Validacao por engine

O registro de validators mapeia adapter para validator. Validadores ausentes
nao permitem apply: o pipeline produz um erro de configuracao/revisao. Os
validadores Kirikiri e Wolf verificam preservacao dos tokens/markup extraidos
pelos respectivos adapters, alem das regras base. A validacao ocorre antes de
emitir manifestos de patch e e repetida ao reconstruir um pacote de retry.

## Erros, diagnostico e privacidade

- Deteccao ambigua ou falha de adapter usa fallback, registra aviso JSONL e
  preserva o scan bruto.
- Falha de SQLite ou JSONL retorna erro operacional sem alterar arquivos do
  jogo; os artefatos ja existentes nao sao apagados.
- Validacao falha com lista de arquivo, chave, regra e trecho seguro; o estado
  e `needs_review`.
- Nenhum token de API, texto completo desnecessario ou caminho fora do projeto
  e enviado ao Tauri fora dos artefatos ja autorizados.

## Testes e criterios de aceite

- Fixture temporaria com cada um dos seis adapters comprova deteccao e o
  fallback quando nao houver adapter.
- Scan JSONL conserva campos legados e inclui o engine/metadados novos.
- Complete, retry, no-tokens e low-cost provam ordem jogo -> global no
  `TranslationDB`, importacao JSONL idempotente e artefato JSONL auditavel.
- Kirikiri e Wolf rejeitam traducao que altera token/markup e permitem uma
  traducao valida; um pacote invalido nao e produzido.
- Todos os testes operam em diretorios temporarios e nenhum escreve em jogo
  real. A suite completa e os contratos JSONL existentes continuam verdes.

## Fora de escopo desta entrega Python

- Criar novo adapter (Unity, RPG Maker MV/MZ ou Smile).
- Alterar os formatos internos de jogo ou aplicar diretamente em um jogo real.
- UI React: a exposicao de adapters, TM e modos sera implementada nas Tasks
  7–10 do plano principal e comprovada na Task 11.
