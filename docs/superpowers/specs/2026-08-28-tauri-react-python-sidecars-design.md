# Design — Migração para Tauri, React e sidecars Python

Data: 2026-08-28  
Status: aprovado pelo desenvolvedor em conversa

## Objetivo

Criar uma nova aplicação desktop para Windows 11 x64 com Tauri 2, React e TypeScript, preservando os CLIs Python como fonte de verdade para varredura, tradução, revisão, aplicação e restauração.

A primeira entrega pública da nova interface deve alcançar paridade funcional completa com a GUI Tkinter e também expor os modos `no-tokens` e `low-cost`. Durante o desenvolvimento, `translation_reference/app/text_scanner_app.py` permanece funcional como fallback. O arquivo `run_scanner_app.bat` só poderá ser removido depois da aceitação final da versão Tauri e de uma aprovação específica do desenvolvedor.

## Decisões aprovadas

- Plataforma inicial: Windows 11 x64.
- Shell desktop: Tauri 2 com backend Rust.
- Frontend: React, TypeScript e Vite.
- Direção visual: manter a identidade Fluent Night já aprovada.
- Backend funcional: preservar os CLIs Python existentes.
- Integração: Rust orquestra dois sidecars Python; React não executa shell diretamente.
- Sidecars: `extract_non_english_text.exe` e `translate_game_text.exe`.
- Protocolo: eventos JSONL opcionais e versionados, sem mudar a saída padrão dos CLIs.
- Distribuição: instalador NSIS x64 no modo por usuário.
- Persistência: configurações, logs e memórias em `%LOCALAPPDATA%`; projetos e relatórios em `Documents`.
- Fallback: manter a aplicação Tkinter executável diretamente durante e depois do desenvolvimento inicial.
- Corte: remover o `.bat` somente após aceite e aprovação específicos.

## Princípios da migração

1. A migração substitui a camada de apresentação e de orquestração, não os algoritmos Python já validados.
2. A interface Tauri nasce em paralelo; nenhum fluxo Tkinter é removido antes da validação de paridade.
3. React trabalha com comandos e eventos tipados, sem montar linhas de comando.
4. Rust valida caminhos, opções e transições antes de iniciar qualquer sidecar.
5. O comportamento padrão dos CLIs continua compatível com os usos atuais.
6. A varredura permanece somente leitura.
7. Escrita em arquivos reais do jogo continua protegida por confirmação, flag explícita, backup, manifesto e verificação.
8. Dependências novas só entram quando reduzem complexidade concreta ou viabilizam uma garantia testável.

## Arquitetura

```text
React + TypeScript
        │ comandos e Channels tipados
        ▼
Tauri / Rust
        │ argumentos validados e processos supervisionados
        ▼
Sidecars Python
        │
        ▼
Relatórios, memórias, backups e arquivos do jogo
```

### React e TypeScript

O frontend apresenta o fluxo Fluent Night, coleta parâmetros e renderiza estados. Ele não recebe uma API genérica de shell, não escolhe executáveis e não fornece argumentos livres.

Responsabilidades:

- apresentar Preparar, Traduzir, Revisar e Aplicar;
- manter o estado visual e os valores de formulário;
- fazer validação de experiência antes da chamada IPC;
- consumir eventos de jobs enviados por `Channel`;
- mostrar progresso, ETA, logs, artefatos e recuperação de erros;
- garantir operação por mouse e teclado;
- não ler nem escrever caminhos arbitrários diretamente.

### Tauri e Rust

Rust é a fronteira de confiança entre a WebView e o sistema operacional.

Responsabilidades:

- expor comandos específicos para cada operação;
- desserializar DTOs com tipos e limites explícitos;
- canonicalizar e validar caminhos do Windows;
- resolver diretórios de dados e projeto;
- montar vetores de argumentos sem passar por `cmd.exe` ou PowerShell;
- iniciar apenas os sidecars declarados;
- registrar processos ativos por identificador de job;
- transmitir eventos estruturados ao frontend;
- cancelar o processo correspondente ao job solicitado;
- interpretar códigos de saída e validar artefatos esperados;
- ler CSV, JSONL, resumos e manifestos por comandos restritos;
- abrir somente artefatos que pertencem a um projeto conhecido;
- impedir que o frontend injete a flag de aprovação do `apply`.

### Python

Python continua sendo responsável por:

- detecção e extração de textos;
- adapters e validators por engine;
- tradução completa, retry, no-tokens e low-cost;
- memória global e memória por jogo;
- geração dos relatórios atuais;
- apply, backup, manifesto e restore;
- preservação de placeholders, markup, encoding e hashes.

Os pontos de entrada atuais permanecem executáveis diretamente. O suporte ao Tauri será aditivo.

## Organização prevista

```text
TradutorDGames/
  desktop/
    package.json
    vite.config.ts
    tsconfig.json
    src/
      app/
      components/
      features/
        prepare/
        translate/
        review/
        apply/
      ipc/
      styles/
      test/
    src-tauri/
      Cargo.toml
      tauri.conf.json
      capabilities/
      src/
        commands/
        jobs/
        paths/
        reports/
        sidecars/
      binaries/
  translation_reference/
    app/
      text_scanner_app.py
    scripts/
      extract_non_english_text.py
      translate_game_text.py
    build/
      ... especificações existentes ...
      tauri/
        ... especificações exclusivas dos sidecars ...
```

Arquivos gerados em `desktop/src-tauri/binaries/`, `desktop/dist/`, `target/`, `build/` e `dist/` não devem ser confundidos com fontes. O plano de implementação definirá quais artefatos são ignorados e quais metadados precisam ser versionados.

O design não autoriza reorganizar adapters, validators ou bibliotecas Python sem uma necessidade comprovada e uma nova validação.

## API IPC

Não haverá comando genérico como `run_command(program, args)`. A superfície conceitual será composta por operações específicas:

```text
start_scan(request, channel) -> job_id
start_translation(request, channel) -> job_id
start_retry(request, channel) -> job_id
start_no_tokens(request, channel) -> job_id
start_low_cost(request, channel) -> job_id
prepare_apply(request) -> apply_summary
apply_translation(confirmed_request, channel) -> job_id
prepare_restore(request) -> restore_summary
restore_backup(confirmed_request, channel) -> job_id
cancel_job(job_id) -> cancel_result
load_review(request) -> review_page
open_artifact(artifact_id) -> open_result
import_translation_memory(request) -> import_result
```

Os nomes definitivos e tipos exatos serão fechados no plano de implementação, mas devem manter essa separação de autoridade. `apply_translation` não aceita um vetor de argumentos nem uma flag textual fornecida pelo frontend.

## Jobs e eventos

Todo processo longo possui identificador próprio e termina em um dos estados:

- `succeeded`;
- `failed`;
- `cancelled`;
- `needs_review`.

O frontend recebe uma união discriminada equivalente a:

```ts
type JobEvent =
  | { event: "started"; jobId: string; operation: Operation }
  | { event: "log"; level: "info" | "warning" | "error"; message: string }
  | { event: "progress"; completed: number; total: number }
  | { event: "artifact"; kind: ArtifactKind; path: string }
  | { event: "finished"; exitCode: number; outcome: JobOutcome };
```

Rust mantém o processo filho em um registro protegido. O cancelamento usa o identificador do job, nunca PID fornecido pelo frontend. Ao fechar a janela com job ativo, a aplicação solicita confirmação e encerra o sidecar antes de sair.

Operações conflitantes ficam desabilitadas enquanto um job relevante estiver ativo. A matriz exata de conflitos será derivada dos arquivos lidos e escritos por cada operação; nenhuma ampliação de concorrência do app atual será inferida sem testes.

## Protocolo JSONL dos sidecars

Os CLIs ganharão um modo opcional de eventos estruturados. Sem esse modo, continuam emitindo a saída humana atual.

Cada linha estruturada contém, no mínimo:

```json
{"schemaVersion":1,"event":"progress","completed":10,"total":100}
```

Eventos previstos:

- `log` para mensagem e severidade;
- `progress` para avanço determinado;
- `artifact` para arquivos produzidos;
- `summary` para contagens finais;
- `error` para falha recuperável ou fatal.

O `jobId` é acrescentado pelo Rust, pois pertence ao supervisor Tauri. Linhas inválidas não derrubam a interface: são registradas como log não estruturado e o código de saída continua determinando o resultado.

Durante a transição, Rust reconhece também `PROGRESS i/N` e as linhas finais atuais. Depois que os testes de contrato cobrirem o JSONL, o parser legado permanece apenas como compatibilidade, sem ser a fonte primária do estado.

### Semântica especial de saída

O modo `no-tokens` já pode retornar código `1` quando existem pendências. No Tauri, isso deve produzir `needs_review`, acompanhado do relatório de pendências, e não uma mensagem de falha técnica.

Códigos não reconhecidos são falha. Um código zero sem os artefatos obrigatórios produz atenção ou falha, conforme o contrato da operação; nunca sucesso silencioso.

## Persistência

### Dados internos e memórias

```text
%LOCALAPPDATA%\TradutorDGames\
  config\
  logs\
  translation-memory\
    global.jsonl
    games\<game-id>.jsonl
```

- Configurações não incluem segredos externos por padrão.
- Logs internos usam rotação.
- Conteúdo completo dos jogos não é copiado para logs internos por padrão.
- Memória global e memórias por jogo ficam em AppData.

### Projetos e relatórios

```text
%USERPROFILE%\Documents\TradutorDGames\
  projects\<game-id>\
    scans\
    translated\
    reports\
    manifests\
```

O usuário pode escolher outro diretório de projeto. O instalador e os sidecars não gravam em `Program Files` nem dependem do diretório temporário do PyInstaller.

Memórias antigas podem ser importadas explicitamente. A importação copia entradas para AppData, registra a origem e não remove nem modifica os arquivos antigos.

## Interface Fluent Night

O frontend reutiliza os tokens aprovados:

- fundo `#0B111B`;
- superfície `#101A27`;
- painel elevado `#182635`;
- borda `#2A4055`;
- campo `#0F1A26`;
- texto principal `#EAF4FC`;
- texto secundário `#91A6B8`;
- acento `#66D4FF`;
- sucesso `#74E6CB`;
- atenção `#F2C66D`;
- erro `#FF7C86`;
- Segoe UI para interface;
- Cascadia Code, com fallback para Consolas, para logs e caminhos;
- espaçamento em múltiplos de 4 px;
- raios de 8 px nos controles e 12–16 px nos painéis.

Contrastes devem ser medidos na implementação. Cor nunca é o único canal de estado.

### Estrutura da janela

1. Barra lateral fixa com as quatro etapas.
2. Área central com uma etapa por vez.
3. Faixa inferior de atividade recente e acesso ao log completo.

Não existe scroll global. Tabela, log e conteúdo central usam scroll local quando necessário.

### Preparar

- pasta do jogo;
- destino do relatório;
- aviso de varredura somente leitura;
- iniciar e parar varredura;
- opções avançadas recolhidas: extensões, tamanho máximo, contexto, lote, deduplicação e proteção de plugins.

### Traduzir

Existem três modos visíveis:

1. Tradução completa, recomendada por padrão.
2. No-tokens.
3. Low-cost.

Cada modo possui uma descrição curta acionável por hover e foco. A informação também aparece de forma persistente abaixo do modo selecionado. A tooltip é fechável com `Esc`, permanece disponível ao mover o ponteiro para seu conteúdo e não contém ações.

Campos condicionais:

- completa: modelo, URL, memória e lote;
- no-tokens: memória e identificação do projeto;
- low-cost: modelo, URL, memória, lote e limite de repetição.

O estado do Ollama aparece apenas nos modos que podem chamá-lo.

### Revisar

- contadores de `tm_hit`, `llm`, `needs_review`, `failed` e estados específicos dos modos econômicos;
- filtro e ordenação;
- tabela com navegação por teclado e scroll próprio;
- retry de `failed` e `needs_review`;
- acesso a CSV, JSONL, Markdown, diretório do projeto e log;
- apresentação de pendências do no-tokens como trabalho de revisão.

TanStack Table é admitido para o modelo de tabela, filtros e ordenação. A virtualização só será adicionada se medições com relatórios reais demonstrarem necessidade.

### Aplicar

- origem e destino;
- quantidade e lista resumida de arquivos afetados;
- estado do manifesto;
- aplicar com confirmação dupla;
- restaurar pelo manifesto;
- separação visual entre ação principal e ação destrutiva.

## Estado do frontend

O fluxo será modelado inicialmente com `useReducer` e contextos focados. Não será adicionada biblioteca global de estado sem evidência de que o reducer se tornou insuficiente.

Cada etapa possui estado explícito:

- bloqueada;
- pronta;
- em andamento;
- concluída;
- atenção;
- erro.

Valores informados pelo usuário permanecem ao navegar entre etapas. Etapas bloqueadas podem ser abertas para mostrar requisitos pendentes, mas não iniciam ações automaticamente.

Não será usado React Router na primeira versão, pois as etapas pertencem a um único fluxo desktop e não exigem URLs independentes.

## Acessibilidade

- Elementos semânticos e controles HTML nativos têm preferência.
- Toda ação é alcançável e acionável por teclado.
- A ordem de foco acompanha a ordem visual.
- O foco usa indicador instantâneo, visível e com contraste verificado.
- Modais prendem o foco enquanto abertos e devolvem o foco ao acionador ao fechar.
- Estados são comunicados por texto e ícone, além da cor.
- Mudanças de progresso usam região viva apropriada sem anunciar cada linha de log.
- Erros bloqueantes são anunciados; mensagens rotineiras usam anúncio não urgente.
- Tooltips funcionam por hover e foco, são fecháveis com `Esc` e não guardam informação exclusiva.
- Animações respeitam `prefers-reduced-motion`.
- A interface permanece funcional com texto ampliado e zoom.
- Botões mantêm rótulos em uma linha e não encolhem abaixo de sua área útil.
- Ações destrutivas não ficam coladas à ação principal.

## Segurança

### Capacidades Tauri

As capabilities devem conceder somente o necessário à janela principal. O frontend não recebe permissão de shell genérica. O plugin de shell, quando usado pelo Rust, só conhece os sidecars declarados.

Seletores de arquivo e pasta podem usar APIs Tauri específicas, mas o caminho retornado é validado novamente no Rust antes de qualquer operação.

### Validação de caminhos

Rust deve:

- rejeitar caminhos vazios;
- canonicalizar caminhos existentes;
- preservar Unicode e espaços;
- distinguir arquivo de diretório;
- validar extensões quando a operação exigir um tipo específico;
- impedir abertura de artefato que não pertença ao projeto conhecido;
- nunca concatenar o caminho dentro de uma string de shell.

### Aplicação de traduções

Antes do `apply`, Rust produz um resumo com destino, origem, arquivos e riscos conhecidos. A interface solicita duas confirmações. Somente uma solicitação confirmada e vinculada ao resumo atual autoriza Rust a acrescentar `--i-approve-write-game-files`.

O frontend não fornece essa flag. Mudança de destino ou artefato invalida a confirmação anterior.

### Restore

Antes do restore, Rust lê e valida o manifesto e informa a quantidade de entradas. Restore exige confirmação explícita. O Python continua responsável por copiar os backups e validar hashes.

## Tratamento de falhas

- Falha ao iniciar sidecar informa executável e ação de recuperação, sem expor comando arbitrário.
- Saída inválida é preservada no log e não é tratada como sucesso.
- Falha do Ollama não encerra a interface.
- Botões voltam a um estado recuperável depois da falha.
- Cancelamento preserva artefatos parciais e os identifica como interrompidos.
- Nenhum artefato parcial é apagado automaticamente.
- Um job não libera a etapa seguinte sem validar seus artefatos obrigatórios.
- O log apresenta código de saída e caminho do log completo.
- Exceções Rust são convertidas em erros tipados; panics não fazem parte do fluxo normal.

## Sidecars e empacotamento Python

Os dois workers serão empacotados para Windows x64 com PyInstaller. As especificações destinadas ao Tauri serão separadas das especificações atuais da GUI e do CLI, evitando quebrar o build existente.

O build deve verificar:

- nome exigido pelo target triple do Tauri;
- funcionamento sem Python instalado;
- módulos e dados necessários aos adapters;
- saída UTF-8 sem abrir console visível;
- execução com caminhos Unicode;
- ausência de dependência da raiz temporária do PyInstaller.

O formato `onefile` é a preferência inicial para simplificar a inclusão como `externalBin`. Se medições demonstrarem custo de inicialização inaceitável, uma distribuição `onedir` só será adotada com uma estratégia explícita de recursos e resolução de caminhos.

## Instalador NSIS

- Target: Windows 11 x64.
- Bundle: NSIS `setup.exe`.
- Modo: usuário atual, sem exigir administrador no fluxo normal.
- WebView: usar o WebView2 distribuído pelo Windows 11 e manter a verificação/bootstrap padrão do Tauri.
- Dados persistentes não ficam dentro da pasta de instalação.
- A desinstalação não remove memórias, relatórios ou projetos sem uma escolha explícita do usuário.
- Assinatura de código pode ser adicionada quando houver certificado disponível; ela não muda a arquitetura.

Não será embutido o instalador offline completo do WebView2 na primeira versão, pois isso aumentaria significativamente o instalador e o target é Windows 11.

## Estratégia de migração

### 1. Congelar contratos

Registrar os argumentos, códigos de saída e artefatos de scanner, tradução completa, retry, no-tokens, low-cost, apply e restore. A suíte Python existente deve permanecer como baseline.

### 2. Adicionar protocolo e sidecars

Implementar eventos JSONL opcionais, builds PyInstaller exclusivos e testes de contrato. O modo padrão dos CLIs não muda.

### 3. Construir o orquestrador Rust

Implementar DTOs, validação, jobs, channels, cancelamento, leitura de relatórios e proteção de apply/restore.

### 4. Construir a interface React completa

Entregar as quatro etapas, os três modos de tradução, revisão, logs, progresso, cancelamento e confirmações.

### 5. Integrar e comparar

Executar fixtures pelos CLIs e pelo Tauri e comparar relatórios, resultados e códigos. Validar memórias, retry e artefatos interrompidos.

### 6. Gerar e testar o NSIS

Validar instalação, primeira execução, desinstalação e execução dos sidecars numa máquina Windows 11 sem Python.

### 7. Aceitar e realizar o corte

Executar a matriz de paridade Tkinter × Tauri. O Tkinter permanece como fallback direto. A remoção do `.bat` exige aprovação final específica.

## Estratégia de testes

### Python

- executar toda a suíte existente;
- adicionar testes do modo JSONL;
- garantir que a saída padrão permaneça inalterada;
- comparar relatórios com fixtures versionadas;
- testar caminhos Unicode e cancelamento seguro.

### Rust

- testes unitários dos DTOs e builders de argumentos;
- testes de canonicalização e rejeição de caminhos;
- testes do parser JSONL e do fallback textual;
- testes do supervisor com sidecar falso;
- testes de cancelamento e fechamento da janela;
- testes de mapeamento de códigos de saída;
- teste negativo comprovando que a flag de apply não vem do frontend;
- teste de escopo ao abrir artefatos.

### React

- Vitest e Testing Library para componentes e reducers;
- estados vazio, pronto, executando, concluído, atenção e erro;
- campos condicionais dos três modos;
- tooltips por hover, foco e `Esc`;
- navegação integral por teclado;
- foco e retorno de foco dos modais;
- filtros e ordenação da revisão;
- mensagens de progresso e erro;
- `prefers-reduced-motion`.

### Integração

- fluxo completo com fixtures controladas dentro da raiz do projeto;
- paridade dos comandos e relatórios;
- falha e indisponibilidade do Ollama;
- cancelamento em diferentes pontos;
- reinício do app após execução parcial;
- importação de memória por cópia;
- apply e restore apenas em cópias controladas, nunca em jogo real durante a implementação.

### Instalação

- Windows 11 x64 limpo;
- usuário sem privilégios administrativos;
- máquina sem Python;
- caminhos com espaços e caracteres japoneses;
- WebView2 presente e cenário de bootstrap;
- instalar, atualizar, desinstalar e reinstalar;
- confirmar preservação de AppData e Documents.

## Critérios de aceite

- A interface Tauri cobre todos os fluxos da GUI Tkinter.
- No-tokens e low-cost estão disponíveis com descrições acessíveis.
- Os CLIs continuam executáveis diretamente com comportamento padrão compatível.
- A suíte Python permanece aprovada.
- Testes Rust e React passam.
- Os formatos atuais de relatório são preservados.
- A varredura não altera arquivos do jogo.
- Apply e restore mantêm confirmação, backup, manifesto e verificação.
- O frontend não possui shell arbitrário.
- Cancelamento não encerra processo alheio e não apaga resultados parciais.
- O instalador funciona no Windows 11 sem Python instalado.
- O fallback Tkinter continua disponível.
- O `.bat` não é removido antes da aprovação final.

## Fora do escopo

- Reescrever adapters, validators ou motor de tradução em Rust.
- Suporte oficial inicial a Linux ou macOS.
- Alterar formatos de relatório ou memória sem uma migração separada.
- Instalar ou configurar Ollama automaticamente.
- Adicionar Unity, BepInEx ou XUnity.
- Atualização automática do aplicativo.
- Distribuição pela Microsoft Store.
- Remover o Tkinter durante o desenvolvimento.
- Aplicar traduções em um jogo real durante implementação ou testes.

## Referências técnicas validadas

- Tauri 2 — sidecars e `externalBin`: https://v2.tauri.app/develop/sidecar/
- Tauri 2 — comandos e Channels: https://v2.tauri.app/develop/calling-rust/
- Tauri 2 — instalador Windows e NSIS: https://v2.tauri.app/distribute/windows-installer/
- PyInstaller — uso e formatos de bundle: https://pyinstaller.org/en/stable/usage.html

