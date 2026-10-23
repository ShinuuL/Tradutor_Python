# tools/_archive/etapa3a — refatoração interrompida (arquivada em 23/10/2026)

Estes quatro arquivos eram **untracked** desde a "Etapa 3a", que parou no meio (ver
`docs/CONTINUIDADE_E_ARMADILHAS.md` §3). Ficaram aqui em vez de serem apagados porque nunca
foram versionados: apagar seria perda definitiva.

| arquivo | origem | o que é |
|---|---|---|
| `core.py` | `src/tradutordgames/core.py` | constantes e helpers de manifesto "movidos" para fora do `pipeline.py` (171 linhas) |
| `game_apply.py` | `src/tradutordgames/game_apply.py` | cópia para a árvore do jogo com `.bak`, manifesto e sha256 (extração truncada, 196 linhas) |
| `tmp_apply.py` | raiz do repo | scratch da sessão, não é código vivo |
| `tmp_cmd_apply.txt` | raiz do repo | saída/roteiro do scratch acima |

## Por que foram tirados do pacote

Evidência (23/10): `grep -r "tradutordgames\.(core|game_apply)|from \.core|from \.game_apply"`
em `src/` + `tests/` só encontra o próprio `game_apply.py` importando `core`. Ou seja, **nada
importa nenhum dos dois**. Módulo órfão dentro do pacote é armadilha: o próximo agente pode
importar `core` achando que é o canônico.

## Como retomar (se o dev decidir terminar a extração)

O diff da tentativa em `pipeline.py` **não** está aqui: está no stash do git.

```powershell
git stash list                 # stash@{0}: On main: etapa3a-incompleta
git stash show -p stash@{0}    # o que a 3a tentou fazer em pipeline.py
```

Rota sugerida se for retomar: promover `core.py`/`game_apply.py` **com testes próprios**
(manifesto ida-e-volta, `.bak` idempotente, sha256), depois `git stash pop` e fechar os testes
que quebrarem. Não faça `git stash pop` antes de ter teste — foi assim que a suíte ficou
vermelha da primeira vez.
