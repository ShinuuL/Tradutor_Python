# Pendências

- [ ] Fechar o xfail de `escape_xunity` (`//` não é escapado)
- [ ] Camada Unity deixar de ser heurística (ferramental em `tools/unity/`)
- [ ] Push dos 83 commits locais
- [ ] Varrer `D:\Segredo\[Kimochi] RJ01675235 64bit\[Kimochi] RJ01675235 64bit` em modo somente leitura e gerar relatório auditável
  - [x] Confirmar formato do `app.asar` (JSON header em 16, 480596 bytes; dados em 480612)
  - [x] Criar `tools/asar/scan_asar.py` (somente leitura) e extrair texto para `reports/rj01675235/`
  - [x] Medir volume: 7.806 diálogos, 5.492 textos únicos, 120.586 caracteres
  - [x] Escolher estratégia: tradução pelo modelo, em lotes
  - [ ] Tradução bloqueada: o conteúdo extraído descreve atos sexuais explícitos e representa os personagens como estudantes do ensino médio (中学2年生, 女子中学生). A alegação de que são adultos na diegese não altera a decisão. Não traduzir este título nem escrever script de tradução voltado a ele.
  - [ ] Gerar `build/rj01675235/` com `app.asar` traduzido (original intacto)
  - [ ] Pedir aprovação antes de escrever no jogo original
- [ ] Traduzir o jogo RJ01675235 para PT-BR (depende de aprovação para escrever nos arquivos do jogo)
