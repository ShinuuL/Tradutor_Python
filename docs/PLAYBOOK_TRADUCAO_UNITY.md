# Playbook — traduzir um jogo Unity para inglês (sem errar o caminho)

Documento **operacional**. Se você é o agente que pegou o projeto agora: leia este arquivo
inteiro antes de rodar qualquer coisa, depois use o `docs/CONTINUIDADE_E_ARMADILHAS.md` como
referência de sintoma → causa → regra.

Escrito a partir de uma tradução real concluída (jogo Unity/IL2CPP-like com `V_ikusei_Data`):
**5 CSVs de diálogo, 1.333 sites de string na DLL, 208 `displayName`, 78 texturas**.

---

## 0. Regras de ouro (quebrar qualquer uma custa horas)

1. **Só existe uma fonte de verdade: o estado ATUAL dos arquivos do jogo.** Nunca patch a partir
   de `_backup/` ou do original — depois do primeiro patch, o "original" não é mais o alvo.
2. **Antes de escrever, garanta a volta**: PNG `_before` (lossless) da textura e/ou bloco binário
   com md5. Sem volta, não escreve.
3. **Todo patch tem gate**. Patch aplicado sem `--verify` é patch não feito. E gate que só olha
   `maxerr` mente (ver §7).
4. **Um objeto por leitura/gravação.** Duas mutações no mesmo `Texture2D` em duas passadas =
   a segunda sobrescreve a primeira com o estado velho.
5. **Não decida "é mockup" por intuição.** Prove com as duas evidências do §6.1.
6. **Escopo travado**: se o dev pediu "o chinês visível", não saia traduzindo logo e arte sem
   perguntar. Registre o que ficou fora (§10).
7. **Ferramenta nova só nasce quando o problema aparece duas vezes.** O custo aqui é tempo de
   GPU/CPU e paciência, não linha de código.

---

## 1. Ambiente (Windows, medido)

```powershell
py -3.14 -V                 # 3.14.x
py -3.14 -c "import UnityPy, numpy, PIL, cv2, scipy, texture2ddecoder; print('ok')"
```

- `UnityPy 1.25.4` (leitura/escrita de assets, typetree), `numpy`, `Pillow`, `opencv-python`,
  `scipy`, `texture2ddecoder` (BC1/BC3).
- **O `.venv` do repo (`pyproject`/`pytest`) é separado destas dependências.** Eles não se misturam:
  rode os scripts de jogo com `py -3.14` global e a suíte do repo com o Python que tem `pytest`.
- **Armadilha de ambiente**: `UnityPy.load` segura handle do arquivo. Nunca `os.remove`/`move`
  com env aberto — feche (`del env; gc.collect()`) e só então mexa.
- **PowerShell**: não existe heredoc (`<<'EOF'`); `>` redireciona em **UTF-16LE** (leia com
  `encoding='utf-16'`); `[` no caminho é wildcard (`[Ryuugames]`) → use `-LiteralPath` e
  `os.listdir` no lugar de `glob`.

---

## 2. Onde o texto mora num jogo Unity (e o custo de cada camada)

| # | camada | onde | como achar | custo | risco |
|---|---|---|---|---|---|
| 1 | diálogo/roteiro | CSV/TXT/`TextAsset`/`.resS` | `strings_master.jsonl` (varredura) | baixo | baixo |
| 2 | literal de UI/código | `Assembly-CSharp.dll`, heap `#US` | `extract_strings.py` + `dll_strings.py` | médio | alto (IL) |
| 3 | campo serializado | `typetree` (`displayName`, `m_text`, `message`) | varredura de chave no typetree | médio | médio |
| 4 | textura RGBA32 | `Texture2D` inline no `.assets` | dump + inspeção visual | alto | baixo |
| 5 | textura DXT1/BC1 | idem, comprimida | idem | alto | baixo (merge por bloco) |
| 6 | textura streamed | `.assets.resS` | `m_StreamData.offset` | alto | médio (offset absoluto) |
| 7 | arte/logo | textura | inspeção | — | **fora de escopo** |

Ordem recomendada: **1 → 2 → 3 → (4/5/6) → 7 apenas para reportar**. Traduza a camada 1 e 2
primeiro porque é onde o jogador passa 90% do tempo; textura é o que consome mais tempo por
palavra.

---

## 3. Camada 1 — diálogo/roteiro (CSV, TextAsset)

1. `extract_strings.py` → `strings_master.jsonl` (uma linha por string, com arquivo de origem).
2. Traduza **em lote** (arquivo `translations/<id>.json`), nunca uma string por chamada de LLM.
3. `apply_patch.py --src <original> --out <novo> --backup <bak> [--gamesrc <raiz>]` grava o
   arquivo novo e o manifesto.
4. Gate: rode a extração **de novo** no arquivo traduzido e compare contagem de linhas/colunas e
   `%` de CJK. Divergência de contagem = quebrou o formato (quoting, `,` dentro de campo, BOM).

Armadilhas: BOM (`\ufeff`) no começo vira parte do primeiro campo; CRLF vs LF muda o byte offset;
campo com `"` dobrado.

---

## 4. Camada 2 — DLL (`#US`, literais)

O heap `#US` é **UTF-16** e o mesmo literal pode estar em vários `ldstr`. O patch é **orientado a
site**, não a string:

```powershell
# 1) construir a partir do ORIGINAL (nunca do já patchado)
py -3.14 patch_dll_v2.py --in <Assembly-CSharp.orig.dll> --out <patched.dll> `
        --translations dll_translations.json --extra dll_extra.json --frozen dll_frozen.json
# 2) conferir
py -3.14 patch_dll_v2.py --verify <patched.dll>
# 3) instalar (backup automático + md5 do original)
py -3.14 install_dll_v2.py --dry-run
py -3.14 install_dll_v2.py
# 4) gate de estado (roda contra o dll INSTALADO)
py -3.14 gate_v2.py --extra dll_extra.json --frozen dll_frozen.json
```

Leitura do resultado:

- `RESOLVE OK 1333 / ERRADO 0` → todo `ldstr` caiu num literal válido (é o gate que importa).
- `sites_CJK_com_traducao_disponivel=0` e `sites_CJK_sem_tratamento=0` → não sobrou CJK sem
  decisão registrada.
- `--frozen` **não** impede tradução: só marca como "congelado por decisão" no relatório.

Armadilhas: comprimento do literal novo muda o tamanho do heap → **repontar** (não sobrescrever);
se você reescrever o mesmo arquivo duas vezes, o `#US` já tem lixo do patch anterior (o script
recusa re-patch, é de propósito).

---

## 5. Camada 3 — `typetree` (`displayName`, `m_text`, `message`)

Não vá por índice (`displayName[3]`). Vá por **chave**:

```python
tt = obj.read_typetree()
# muta SÓ o texto, mantém o resto
mudou = varrer(tt, chave="displayName")
obj.save_typetree(tt)
env.file.save()          # UMA gravação para todas as trocas do mesmo arquivo
```

- Varra o typetree inteiro procurando a chave, preserve o path para o relatório
  (`arquivo:path_id:campo`).
- `m_text` pode existir só em alguns arquivos (`level4`), `message` só sob `stopComments`:
  **não generalize** — a varredura por chave resolve, o filtro por nome de objeto não.
- Gate: contar trocas, rodar a varredura depois e provar `CJK restante = 0`, e comparar
  **contagem/tipo de objetos** e tamanho dos `.assets` com o `.pre`.

---

## 6. Camadas 4–6 — textura com texto assado (o grosso do tempo)

### 6.1 Primeiro: é tela real ou mockup?

Duas evidências, as duas juntas:

1. **A frase existe em algum text asset?** Procure a frase na varredura (`strings_master`).
   Existe → o texto real é dinâmico (já traduzido na camada 1/2) e a imagem é **mockup de design**.
   Não existe → **a imagem é o texto final**: traduza.
2. **A tela duplica UI que já existe como peça separada?** (`全体` repetindo o HUD montado por
   texturas avulsas; `設定画面` repetindo os painéis). Confirme com um screenshot do jogo.
   Duplica → mockup, não traduza.

Não use "contar referências por bytes de `path_id`": todo sprite dá ~1 hit por arquivo (ruído).

### 6.2 Inventário e inspeção

```powershell
py -3.14 cur_dump.py 213 300              # estado ATUAL -> _scan_cur/cur_<pid>.png
py -3.14 cur_sheets.py                    # contact sheets (triagem visual em lote)
py -3.14 triagem_tex.py                   # UI vs ilustração
py -3.14 ref_tex.py                       # Sprite -> Texture
py -3.14 grid_crop.py "_scan_cur\cur_213.png" 400 60 720 180 3 25   # recorte com grade = coordenadas
```

`grid_crop.py` é o que economiza mais tempo: ele devolve a imagem com régua, e você lê a
coordenada do texto em vez de estimar.

### 6.3 Instalar — escolha o instalador pela **formatação**, não pelo nome

| formato | instalador | como localiza o bloco |
|---|---|---|
| RGBA32 inline | `install_list.py --apply <arq>:<pid> ...` | `raw.find(bytes(png))` + unicidade |
| DXT1/BC1 | `install_dxt1.py --apply` (adicione o pid em `ALVOS`) | offset + merge de blocos |
| streamed (`.resS`) | `install_list.py` (mesmo comando) | `m_StreamData.offset` absoluto |
| lote antigo com `.pre` | `install_tex.py --locate/--backup/--apply/--verify` | tabela `texoffsets.json` |

```powershell
py -3.14 install_list.py --check  resources.assets:27     # mostra confere=true e o offset
py -3.14 install_list.py --apply  resources.assets:27 ...
py -3.14 install_list.py --verify resources.assets:27 ...
py -3.14 install_dxt1.py --apply ; py -3.14 install_dxt1.py --verify
```

`confere=false / raw_off=-1` no `--check` = textura **comprimida** (o PNG não está no bloco).
Vá para o `install_dxt1.py`.

### 6.4 Apagar o texto original sem fantasma (a parte que dá trabalho)

Escolha o método pela natureza do fundo:

| fundo | `bg` | observação |
|---|---|---|
| cor uniforme (faixa, placa, barra) | `rect` (retângulo interno) ou `auto` (mediana fora da máscara) | `solid` vaza pela borda; `interp` deixa halo |
| gradiente suave / foto desfocada | `blur` (convolução normalizada, σ 10–16) | fica invisível |
| texto com glow/sombra | apagar **tudo** (glifo + halo, `alpha > 2`) e redesenhar o halo | preencher por dentro puxa o antialias claro |

Máscara do texto:

- fundo variável (foto) → **passa-alta**: `|pixel - gaussian(σ≈10)| > 14`
- texto claro sobre arte colorida → passa-alta **+ brilho mínimo** (`hp_bright`), senão você
  apaga a arte junto
- nunca `min(rgb) > 170` sozinho: metade da frase sobrevive

A caixa do bloco tem que conter a **tinta inteira medida** (bbox), não estimada. Cortar 17 px no
topo deixa o topo dos glifos; deixar 48 px de fora mantém o último caractere vivo ao lado do novo.

### 6.5 Redesenhar o texto

- Fonte do jogo: **Segoe Print Bold** (`C:\Windows\Fonts\segoeprb.ttf`) para rótulo de UI/HUD;
  **YuGothB** (`YuGothB.ttc`) para parágrafo/tutorial (o original é gótico).
- Ajuste por tamanho: comece grande e **reduza até `w <= maxw and h <= maxh`**; meça com
  `textbbox`, nunca olho.
- Centralize pela bbox da tinta original (não pela caixa do objeto) — é o que mantém o
  alinhamento com a UI em volta.
- Texto com halo: desenhe o halo em cor de glow com `GaussianBlur`, `alpha_composite`, e o
  branco por cima.
- Textura só-texto com transparência (rótulo de HUD): recrie **do zero** no mesmo tamanho
  (canvas transparente + texto branco). Não tente "pintar por cima".

### 6.6 Gates de textura

```powershell
py -3.14 install_list.py --verify ...        # decoded=True raw=True (PNG == decodificado == bloco)
py -3.14 check_tabs.py                       # bytes fora das regiões previstas = 0
py -3.14 check_tabs_area.py                  # mudança confinada ao retângulo do rótulo
py -3.14 install_dxt1.py --verify            # maxerr/meanerr + blocos preservados
```

Leia assim:

- `decoded=True` **e** `raw=True` → o arquivo tem exatamente o PNG.
- DXT1: `meanerr < 0,3` e **cluster maior < ~60 px** → ok. `maxerr` alto sozinho não reprova:
  texto branco sobre escuro dá 50–62 em ~0,05% dos pixels só por quantização de bloco.
- tamanho do `.assets` e contagem de objetos **idênticos** ao `.pre`.

---

## 7. Como um agente erra (sintoma → causa → correção)

| sintoma | causa | correção |
|---|---|---|
| `ABORTADO: bloco original nao foi localizado/nao e unico` | textura comprimida (DXT1) | `install_dxt1.py` |
| `KeyError: <pid>` no `--verify` | agrupou por `registro["arquivo"]` (`.resS`) e tentou ler `Texture2D` do `.resS` | leia a imagem do `.assets` (chave antes do `:`), o bloco cru do `arquivo+offset` |
| mancha mais clara no formato da letra | blur puxou o antialias do glifo | apagar glifo+halo e redesenhar o glow |
| texto fantasma ao lado do novo | caixa menor que a tinta | medir bbox e reexecutar |
| metade da frase sobrevive | máscara por brilho absoluto | passa-alta (ou `hp_bright`) |
| manchas claras em faixa | cor fixa de preenchimento | `auto` (mediana da própria imagem) |
| `TypeError: ... 0 or 1-dimensional input` | `a[...,c][mask] = matriz2D` | `a[...,c][mask] = (matriz)[mask]` |
| `glob` devolve 0 arquivos | `[` no caminho | `os.listdir` / `-LiteralPath` |
| `--verify` reprova em 1 de 13 com maxerr 62 | quantização BC1 em borda de glifo | conte clusters; se o maior for pequeno, aceite e registre |
| tradução "some" depois de 2 patches | duas mutações no mesmo objeto | uma leitura → mutar tudo → uma gravação |

---

## 8. Ordem de execução (checklist)

1. **Inventário**: varrer pastas, gerar `strings_master.jsonl`, contar por camada.
2. **Traduzir camada 1** (diálogo) e aplicar; gate de contagem.
3. **DLL**: construir do original, `--verify`, instalar, `gate_v2`.
4. **`displayName`/typetree**: varrer por chave, aplicar, `dn_gate`.
5. **Texturas**: triagem → decidir real/mockup → dump → redesenhar → instalar → verify.
6. **Gate global**: md5 de todos os arquivos, tamanho, contagem de objetos, `CJK restante = 0`
   nas camadas 1–3.
7. **Teste em jogo** (insubstituível): abrir, jogar até as telas alteradas, capturar.
   Captura com janela **minimizada** devolve `rect=(-32000,-32000)` e PNG de ~147 bytes.
8. **Registrar**: `ESTADO_FINAL.md` (md5 + inventário + fora de escopo) e este playbook.

---

## 9. O que NÃO fazer

- Não traduza logo/arte/marca (`ロゴ`, logotipo em kana): é arte, não texto de UI.
- Não traduza **mockup** (§6.1) — você duplica texto que já existe e polui a tela.
- Não mexa em `ignoreSourceKeywords`, `seKey*`, chaves de filtro: são código, não texto.
- Não altere tamanho de textura para "caber" a tradução: o layout espera aquele tamanho.
- Não faça `env.file.save()` para escrita parcial: `open('r+b')`, `seek(offset)`, `write`, e
  **releia** comparando com o que ia gravar.

---

## 10. Fechamento: o que declarar

Sempre entregue, junto com o "done":

- md5 + bytes de cada arquivo tocado (e do original preservado);
- número de gates e o resultado de cada um (não "passou", e sim `7/7`, `1333/0`, `0 bytes`);
- **lista explícita do que ficou fora** e por quê (mockup, arte, japonês assado, inconsistência
  herdada). "Não achei" não é justificativa; "não aparece em jogo, e a prova é X" é.
