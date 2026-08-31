# Task 12 — Release Windows 11 com NSIS

## Autoridade e pre-requisitos

- Requer Tasks 1–11 concluidas, revisadas e com working tree conhecida.
- Plataforma suportada: somente Windows 11 x64.
- Empacotador: Tauri 2 com NSIS em `currentUser`.

## Objetivo

Produzir um instalador NSIS reproduzivel com os dois sidecars Python, validar o
aplicativo instalado sem Python do sistema e atualizar documentacao/ROADMAP
somente com evidencias medidas.

## Conteudo do bundle

O build recompila os sidecars PyInstaller `extract_non_english_text` e
`translate_game_text` para `x86_64-pc-windows-msvc`, valida PE x64 e `--help`,
e os inclui via `externalBin`. A WebView nao recebe shell generico; capabilities
continuam minimas.

O instalador usa escopo por usuario atual. Desinstalar remove binarios e atalhos,
mas preserva memoria, configuracoes e historico em
`%LOCALAPPDATA%\\TradutorDGames`, conforme aprovado. Projetos e relatorios em
Documents tambem permanecem.

## Fallback e compatibilidade

O aplicativo Tkinter permanece documentado e funcional como fallback durante a
migracao. `run_scanner_app.bat` permanece no repositorio e no processo atual;
sua remocao exige nova aprovacao explicita e nao faz parte desta Task.

## Gates de release

Antes do bundle, executar suites Python, Rust, Clippy, React, lint e build. Em
seguida reconstruir sidecars e executar `tauri build --bundles nsis`. O release
nao e aprovado com warnings novos, testes ignorados sem justificativa ou
metricas copiadas de execucao antiga.

O smoke instalado no Windows 11 valida:

- abertura sem Python disponivel no PATH;
- persistencia em AppData e projetos em Documents;
- pasta Unicode e scan somente leitura em fixture;
- modos completo, sem tokens e baixo custo;
- engine desconhecida e os seis adapters suportados em fixtures;
- indisponibilidade do Ollama e cancelamento recuperavel;
- relatorio, filtros, previa, retry, progresso e ETA;
- apply apenas ate o segundo resumo, sem confirmar escrita em jogo real;
- restore apenas com fixture controlada e manifesto de teste;
- desinstalacao preservando memoria/configuracoes aprovadas.

## Documentacao e roadmap

README descreve desenvolvimento, Tauri, fallback Tkinter, paths de dados e
limitacoes. README de build registra versoes/commands de Python, Node, Rust,
PyInstaller, sidecars e NSIS. ROADMAP recebe data, contagens, caminho/hash do
instalador e limitacoes reais; Unity/Fase 6 nao e declarado suportado.

## Criterios de aceite

- Dois sidecars PE x64 passam smoke e estao no bundle.
- Todas as suites e linters passam em execucao recente.
- NSIS `*-setup.exe` e produzido e seu SHA-256 registrado.
- Smoke instalado conclui os casos acima sem jogo real.
- Tkinter e `.bat` continuam presentes.
- Documentacao nao contem contagens ou estados obsoletos.
- Revisao final nao encontra shell arbitrario nem permissao ampliada.

## Fora de escopo

Assinatura comercial de codigo, Microsoft Store, auto-update, suporte fora do
Windows 11 x64, Unity/BepInEx/XUnity e remocao do fallback.
