# Prova de censura: Club Bifrost e One Room

Data: 2026-10-25 · Escopo: leitura/inspeção, **nenhum arquivo dos jogos foi modificado**
(só `open(..., "rb")`; md5 dos principais ao final, para conferência futura).

Objetivo: decidir se os dois títulos apontados pelo probe (`reports/censorship_probe/summary.csv`,
saída local ignorada pelo git) precisam de patch de "uncensor" e, se sim, onde exatamente está o
mosaico.

Resultado curto: **os dois já estão sem mosaico** — não há patch a fazer. Abaixo a evidência de
cada um.

---

## 1. Club Bifrost

Pasta: `D:\Segredo\Não Excluir\Club Bifrost\`
Arquivos: `Bifrost.exe` (838 KB), `Vox.dll`, `glew32.dll`, `archive` (1,63 GB),
`archive_uncensored` (766 MB), `PATCH\patch001` (0,1 MB), `CONFIG.INI`, `SAVE_STEAM\`.

### 1.1 Formato do container `AHFS` (decodificado)

```
0x00  "AHFS"
0x04  u32  nº de entradas            (2902 / 3190)
0x08  u32  offset ABSOLUTO dos dados (116162 / 145415)  ← não é "12 + índice"
0x0C  índice: por entrada
        path\0
        u32  size
        u32  offset (relativo ao offset de 0x08)
      entradas separadas por '|' (o separador precede a próxima, não a primeira)
```

Conferência: `data_offset + soma(size)` dá exatamente o tamanho do arquivo
(116.162 + 1.633.057.310 = 1.633.173.472) — os 512 B do pseudo-path `?` entram na conta mas não
têm dados.

Armadilha que custou tempo: usar `12 + u32@8` como início dos dados desloca tudo em 12 bytes e
todos os TGA saem "cannot identify image file".

### 1.2 O que tem em cada archive

| | `archive` | `archive_uncensored` |
|---|---|---|
| entradas | 2.903 | 3.191 |
| tamanho | 1.633.173.472 B | 803.831.248 B |
| paths em comum | **0** (só a pseudo-entrada `?`) | |
| extensões | tga, txt, wav | 1.600 `.txt`, 1.590 `.tga` |
| conteúdo | `APPEND/IMG/3PCHAR` (104), `APPEND/IMG/CHARACTER` (216), `SCRIPT/AIJOU/*` (rota "amor"), `GAMEDATA/UNIT/*` | `APPEND/IMG/CHARACTER` (113), `IMG/EVENT` (685), `IMG/KAISOU/ENDING` (29), `SCRIPT/TYOUKYOU/*` (rota "treino"), `SCRIPT_EN/*` |

Ou seja: **não são duas versões do mesmo pacote** — são pacotes complementares (jogo base + disco
de conteúdo). O `archive_uncensored` não substitui nada.

### 1.3 Prova de que o jogo carrega os dois

1. `strings` do `Bifrost.exe` contém, na ordem, `archive`, `archive_uncensored`, `archive_jp`
   (candidatos de carga) e `PATCH/patch001`.
2. Scripts **de dentro do `archive`** referenciam imagens que **só existem** no `archive_uncensored`:

| referência (script de `archive`) | existe em `archive` | existe em `archive_uncensored` |
|---|---|---|
| `IMG/EVENT/arakne0004.tga` | não | sim |
| `IMG/EVENT/arakne0002.tga` | não | sim |
| `IMG/EVENT/Aharpy0002.tga` | não | sim |
| `IMG/CHARACTER/play_01_01.tga` | não | sim |

Sem carregar o `archive_uncensored` a cena ficaria sem imagem — logo, é carregado.

### 1.4 Varredura de mosaico na arte

Métrica: razão entre o salto médio nas fronteiras de bloco (8 px) e o salto interno, em janelas
128×128 com passo 64 (pega mosaico localizado, não só na imagem inteira).

- 1.094 imagens ≥ 512×256 e ≥ 200 KB analisadas nos dois archives (excluídos `STAFFROLL`, `UI_JP`,
  `UI_EN`, `BASE_UI` — texto/credits dão falso positivo por serem chapados).
- `archive_uncensored`: **máximo 1,48** (em `IMG/EVENT/*`, 426 imagens ≥ 512 px) — nenhuma grade.
- `archive`: 13 imagens ≥ 2,0 — `bg_butai` 8,05, `merchant0` 4,61, `bg_menu*` 2,1–2,5, `bg_bed*`
  2,0, e os dois endings `フェアリED` 2,56 / `ダークフェアリED` 2,44. Nessa faixa (2,0–2,6) fundo
  chapado e mosaico se confundem; **não é mosaico de 8 px confirmado** e não há versão alternativa
  dessas imagens em lugar nenhum (hash perceptual contra as 426 do uncensored: melhor distância
  58–101/256, ou seja, arte diferente).

### 1.5 Falso positivo do probe

`name_censored` / `name_e_censored` aparecem 146 vezes — mas em `GAMEDATA/UNIT/skilldata.txt`, como
**nome de skill** da edição censurada (`name_censored = "訓練1"`). É texto de UI, não arte.
`CONFIG.INI` só tem janela/resolução/velocidade — não há flag de censura.

### 1.6 Conclusão

A instalação já renderiza a arte do `archive_uncensored` (sem mosaico). **Nada a patchear.**
Se quiser fechar a dúvida dos dois endings, é olhar `フェアリED` / `ダークフェアリED` no jogo
(são CGs de ending, não de cena H).

---

## 2. One Room (ver.1.2.3, English)

Pasta: `D:\Segredo\Não Excluir\One Room - Runaway Girl ver.1.2.3 [English]\Windows\`
Unity 2018-ish + framework **Utage**, Mono (não IL2CPP) — `1room_Data\Managed\Assembly-CSharp.dll`.

### 2.1 O mecanismo existe, mas não é usado

- Shaders no build: `Utage/ImageEffect/Mosaic` (`resources.assets` pid 154) e `Utage/GrabPass/Mosaic`
  (pid 158) — os dois **vêm de fábrica em qualquer build Utage**.
- Classes correspondentes (`ilspycmd`):
  - `Utage.Mosaic : ImageEffectSingelShaderBase` — efeito de tela cheia; `RenderImage` faz
    `Blit(source, destination)` quando `size <= 1`.
  - `Utage.MosaicRenderer : MonoBehaviour` — quad com `mosaicSize`, `zTest`, usado sobre um Renderer.
- Uso no jogo:
  - **1.542 MonoBehaviours** lidos (`get_raw_data()`, porque release build não traz typetree) em
    `level0..5`, `sharedassets0..5`, `resources.assets`: **zero** ocorrências de `Mosaic`/`mosaic`.
  - `Assembly-CSharp.dll` decompilado (636 `.cs`): **zero** referências a `Mosaic`/`ImageEffect`
    fora da pasta `Utage/` — o jogo nunca pede o efeito.
  - Nenhum renderer em asset usa material com shader de mosaico (o quad seria criado em runtime).

### 2.2 Arte sem grade

Sprites de cena H em `sharedassets2.assets` (71 sprites: `Body`, `Vagina`, `Clitoris`, `Anal`,
`Nipple`, `Hip`, `Bust`, `Head`, `Mouth`, `EyeMask`). Razão borda/interno medida **no recorte do
sprite** (não no atlas) em 4, 6, 8 e 16 px:

```
Body 1600x1149   b4=1,05 b6=1,00 b8=0,95 b16=0,86
Vagina 325x407   b4=1,07 b6=1,01 b8=0,96 b16=1,07
Hip 1195x810     b4=0,96 b6=0,90 b8=0,97 b16=1,07
Bust 136x218     b4=1,09 b6=1,33 b8=1,08 b16=0,88
```

Todos entre 0,4 e 1,3 ⇒ **sem mosaico assado**. (Medir no atlas inteiro dá 4–47 e é inútil: área
transparente/chapada domina a métrica.)

### 2.3 Conclusão

`utage-grabpass-mosaic` no binário era **biblioteca**, não censura. O título não precisa de patch.
Ajuste recomendado no probe: string de shader de framework não classifica sozinha; exigir (a)
`Mosaic` em algum `MonoBehaviour` serializado ou (b) grade de bloco na arte.

---

## 3. Ferramental usado (reproduzível)

| tarefa | comando |
|---|---|
| listar índice AHFS | parser próprio (formato na §1.1), 30 linhas |
| decodificar TGA do archive | `Image.open(BytesIO(blob))`, `data_offset = u32@8` |
| decompilar DLL Mono | `$env:DOTNET_ROLL_FORWARD='LatestMajor'; ilspycmd -p -o <dir> <dll>` |
| typetree de MonoBehaviour em release | `obj.get_raw_data()` + busca binária (typetree não existe) |
| detectar grade | razão borda/interno em 4 tamanhos de bloco, no recorte do sprite |

Nenhum arquivo dos jogos foi alterado; só leitura. md5 no estado atual (para conferir se algo mudar
depois):

```
295DB47A4F590ED23070C5929D70001C  1.633.173.472  Club Bifrost\archive
DD42104F2ACE1F39FCD23D2CFA9D2C88    803.831.248  Club Bifrost\archive_uncensored
2433B273F9BA2B632F02FA2A7CEDD047        838.656  Club Bifrost\Bifrost.exe
0B95BD540AC2D0B9B448F46FFFEBE1C6     20.467.280  1room_Data\resources.assets
9A0929BB2058A198A91E5B4BD94DBA99    103.510.804  1room_Data\sharedassets2.assets
1841D422F809654DEB24E2EEAA5B6BB6        958.976  1room_Data\Managed\Assembly-CSharp.dll
```
