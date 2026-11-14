# Investigacao: Digimon Story - Sunburst (NDS) - formato, extracao e escrita

**Data:** 2026-10-26
**Objetivo:** mapear o formato da ROM, extrair os textos em japones e provar que a
extracao e reproduzivel e somente leitura, antes de qualquer traducao.
**Status:** Fase 1 concluida (somente leitura) e Fase 2 concluida (fonte com
acentos + repack com round-trip byte-exato, escrevendo apenas em copia de teste).
**Escopo:** `tradutordgames.adapters.nds` (leitura) + `nds_write` (escrita) +
relatorios em `reports/nds_sunburst/`. Nenhum byte da ROM original foi alterado.

---

## 1. Alvo

| Item | Valor |
| --- | --- |
| Arquivo | `Digimon Story - Sunburst (Japan) (Rev 1).nds` |
| Tamanho | 67.108.864 B (0x4000000, 64 MiB) |
| SHA-256 | `a92788836ddf4fbe00e3f9db7a14ea1f5dc3361cdc4cec088a19a8634838e0fb` |
| Titulo interno | `DSTORY2_SUN_` |
| Gamecode | `A3VJ` |
| ARM9 | offset 0x4000, RAM 0x2000000, tamanho 0x12C018 |
| FNT | offset 0x2A2A00, 68.649 B |
| FAT | offset 0x2B3800, 87.360 B (10.920 entradas) |
| Overlay table | offset 0x130200, 18 overlays (IDs 0-17) |

O hash acima foi recalculado depois da extracao e bate com o do manifest. Leitura
feita sempre com `open(..., "rb")`; o adapter nunca abre a ROM para escrita.

---

## 2. Nitro FS (FNT/FAT)

- 10.902 arquivos nomeados, em `dat/` e `dwc/`.
- IDs de arquivo 0-17 sao os overlays; o ID 18 em diante vem do FNT.
- A FAT deste cartucho **nao guarda o tamanho**: o segundo `u32` de cada entrada
  e o **offset final** do arquivo. Exemplo, `MSG.PAK`:

  | campo | valor |
  | --- | --- |
  | offset inicial | 0x640800 |
  | segundo campo | 0x75B0CC |
  | tamanho real | 0x75B0CC - 0x640800 = 0x11A8CC (1.157.324 B) |

  Ler o segundo campo como tamanho produz arquivos de ate 64 MB e estoura a ROM.
  O adapter detecta o modo globalmente (todas as entradas com segundo campo
  `>=` offset => modo "offset final") e expoe `fat_end_offsets` no metadata.
  Com a deteccao correta, `truncated_files` fica vazio; no modo errado eram
  2.767 arquivos aparentemente truncados.
- Nomes/estruturas do FNT: tabela principal de diretorios (`u16` em FNT+6 * 8),
  raiz implicita em `0xF000`, primeira entrada de arquivo em FNT+4.

---

## 3. MSG.PAK - onde esta o texto

Arquivo `dat/MSG.PAK`, ID 22, offset 0x640800, 1.157.324 B.

### 3.1 Layout

```
u32 group_count (99)
[group_count] { u32 offset_relativo, u32 tamanho }   // 8 B cada
dados dos grupos em 0x31C
```

Cada grupo:

```
u32 offset[0] ... offset[n-1]     // tabela de offsets relativos ao grupo
strings em u16 LE a partir de offset[0]
```

- `n = offset[0] / 4`.
- O fim de uma string e o inicio da proxima (ou o fim do grupo).
- Terminador `0xFFFE` (fim de mensagem) ou `0xFFFF` (fim de bloco/linha de tabela).
  Algumas entradas tem **dois** `0xFFFF` de padding no fim.
- 4 strings nao tem terminador nenhum (grupo 2 indice 36 e grupo 4 indices
  55, 60 e 65); o adapter aceita e registra.
- O bit 31 do campo tamanho do grupo esta setado em **todos** os 99 grupos e nao
  afeta o tamanho (`tamanho & 0x7FFFFFFF`). Tratar o campo como tamanho puro
  quebraria todos os grupos.

### 3.2 Contagens

| Metrica | Valor |
| --- | --- |
| Grupos | 99 (0-85 com texto; 86-98 vazios) |
| Strings | 14.637 |
| Strings vazias | 92 |
| Strings nao vazias | 14.545 |
| Textos unicos | 11.909 |
| Strings sem terminador | 4 (aceitas e registradas) |

### 3.3 Categorias (por faixa de grupo)

| Faixa | Categoria | Entradas | Conteudo observado |
| --- | --- | --- | --- |
| 0 | `nds_msg_battle` | 71 | mensagens de batalha ("...たちは ぜんめつした") |
| 1-8 | `nds_msg_quiz` | 1.677 | perguntas de quiz/conversa com o Digimon |
| 9-20 | `nds_msg_item` | 1.668 | itens, tecnicas, digimentais, requisitos |
| 21 | `nds_msg_credits` | 37 | creditos |
| 22-24 | `nds_msg_tutorial` | 115 | tutoriais (batalha, evolucao, comunicacao) |
| 25-28 | `nds_msg_tournament` | 803 | torneios e objetivos |
| 29-38 | `nds_msg_encyclopedia` | 932 | "ずかん" (enciclopedia) e placeholders |
| 39-85 | `nds_msg_dialogue` | 9.242 | dialogo de historia (200 strings por grupo) |

Grupos 39-85 seguem um padrao fixo de 200 strings cada (46 grupos), com o grupo 85
tendo 86 (ultimo bloco de dialogo). Em 29-38, nove grupos tem 100 strings e o
grupo 38 tem 32. Dentro da enciclopedia, 471 strings sao placeholder
(`ずかん みしよう`, "figura nao usada") e 64 sao `データ みにゅうりょくNNNN`
(tela de entrada de dados) - nao precisam de traducao.

---

## 4. Codificacao do texto

Cada caractere e um `u16` que indexa a fonte (`font00.ntt`). O mapa abaixo veio
de strings conhecidas (nomes de Digimon, menus, mensagens de sistema) e foi
conferido pela coerencia das sequencias de kana na ordem gojuon - nao houve
comparacao pixel a pixel com a tela do jogo.

| Faixa | Conteudo |
| --- | --- |
| 0x00 | espaco |
| 0x01-0x0A | digitos 0-9 |
| 0x0B-0x1F | `/ % : . , 、 。 ？ ( ) + - = ー 〜 … 「 」 ±` |
| 0x20-0x39 | A-Z |
| 0x3A-0x53 | a-z |
| 0x54-0x81 | hiragana base (あ-ん) |
| 0x82-0x9A | hiragana com dakuten/handakuten |
| 0x9B-0xA3 | hiragana pequeno (ぁぃぅぇぉっゃゅょ) |
| 0xA4 | desconhecido (1 caractere, ainda nao identificado) |
| 0xA5-0xD2 | katakana base (ア-ン) |
| 0xD3-0xF5 | ヴ, katakana com dakuten e katakana pequeno |
| 0xF6-0x13B | kanji (ver 4.2) |
| 0xFFE9-0xFFF2 | tags de formatacao/variavel (ver 4.1) |
| 0xFFFD | quebra de linha -> `{BR}` |
| 0xFFFE | fim de mensagem -> `{END}` |
| 0xFFFF | terminador de bloco -> `{TERM}` |

### 4.1 Tags internas

Contagem de ocorrencias no MSG.PAK inteiro:

| Codigo | Ocorrencias | Papel provavel |
| --- | --- | --- |
| 0xFFFD | 29.316 | quebra de linha |
| 0xFFEE | 7.048 | nome de lugar (`{0xFFEE}ダークムーンCITY{0xFFEE}`) |
| 0xFFE9 | 1.864 | abre/fecha bloco de enciclopedia |
| 0xFFED | 1.515 | nome do jogador |
| 0xFFEA | 994 | destaque de item |
| 0xFFEF | 70 | tag pontual |
| 0xFFF0 | 136 | tag pontual (ex.: `LV{0xFFF0}`) |
| 0xFFF1 | 41 | tag pontual |
| 0xFFF2 | 81 | tag pontual |
| 0x00F9-0x0100 | ~780 | controles inline (nome, variavel, marcador) misturados com kanji |

O relatorio preserva todas como texto (`{BR}`, `{0xFFEE}` etc.), para que a
traducao nunca as perca. Como o jogo usa o mesmo fluxo de bytes na hora de
renderizar, o round-trip precisa reproduzir exatamente esses tokens.

### 4.2 Kanji

A fonte tem 480 slots (0x000-0x1DF, ver secao 5). Os 70 ultimos (0xF6-0x13B) sao
kanji e apenas **48 deles** aparecem no jogo, somando **4.143 ocorrencias**. Ou
seja, o vocabulario de kanji deste jogo e pequeno e pode ser fechado por contexto
(as traducoes entre parenteses sao hipoteses de leitura):

| Codigo | Ocorrencias | Contexto |
| --- | --- | --- |
| 0x0133 | 505 | `これ{0x0132}{0x0133}の とっく` (これ以上の特訓) |
| 0x0108 | 354 | `{0x0107}{0x0108}できるように` |
| 0x0132 | 288 | `これ{0x0132}{0x0133}の` |
| 0x0107 | 278 | `ランクに{0x0107}まないと` |
| 0x0113 | 238 | `{0x010E}{0x010F}{0x0113} までだね` |
| 0x0137 | 218 | `のファーム{0x0137}で〜` |
| 0x0114 | 156 | `{0x0114}てられるデジモン` |
| 0x0115 | 101 | `まぼろしの{0x0115}で` |
| 0x0121 | 84 | `{0x0121}ぞくせいワザ` (属性) |
| 0x010B | 80 | `デジモンは {0x010B}{0x010C}{0x0112} までだね` |

Os outros 38 codigos tem entre 1 e 74 ocorrencias. Enquanto a identidade nao for
fechada, eles saem como `{0xXXXX}` no relatorio - e o valor cru fica no JSONL,
entao nada se perde. Fechar esse mapa e trabalho da fase de traducao (leitura por
contexto), nao desta extracao.

---

## 5. Fontes no cartucho

| Arquivo | Offset | Tamanho |
| --- | --- | --- |
| `dat/font/font00.ntt` | 0x1FAE600 | 31.688 B |
| `dat/font/font00a.ntt` | 0x1FB6200 | 16.310 B |
| `dat/font/font_b00.ntt` | 0x1FBA400 | 41.608 B |
| `dat/font/font_b01.ntt` | 0x1FC4A00 | 41.608 B |
| `dat/font/font_dg.ntt` | 0x1FCF000 | 21.128 B |
| `dat/font/font_mini.ntt` | 0x1FD4600 | 7.624 B |
| `dat/font/font_n.ntt` | 0x1FD6600 | 8.456 B |
| `dat/font/font_s.ntt` | 0x1FD8800 | 4.360 B |
| `dat/font/font_s2.ntt` | 0x1FD9A00 | 3.272 B |

- `font00.ntt` e a fonte das mensagens (glifos 8x16). Os diagnosticos desta fase
  apontam 480 slots (0x000-0x1DF), com 0x13C-0x1DF **livres** (164 slots) - espaco
  de sobra para `Á É Í Ó Ú Ã Õ Ç` maiusculos e minusculos.
- `font_b00.ntt` (16x16, usada em titulos/menus grandes) usa outra ordem de
  glifos; precisa de mapa proprio.
- `font00a.ntt` nao contribui visualmente.
- O layout interno do `.ntt` foi confirmado byte a byte na Fase 2: veja a
  secao 5.1.

### 5.1 Formato do `.ntt` (confirmado)

```
u32  tamanho do arquivo menos 4   (0x7BC4 para o font00.ntt)
u16  largura do glifo             (8)
u16  altura do glifo              (16)
N x 66 bytes, N = 480 (codigos 0x000..0x1DF)
    u8   avanco horizontal em pixels (espaco = 4)
    u8   reservado (sempre 0)
    64 B bitmap 8x16 em 4 bpp, 4 bytes por linha,
         nibble baixo = pixel mais a esquerda,
         valores 0 = vazio, 1 = antialias, 2 = traco cheio
```

- Total: `8 + 480 * 66 = 31.688 B`; a divisao fecha sem sobra.
- O indice do registro **e** o codigo usado no `MSG.PAK`: 0x01 = `0`,
  0x20 = `A`, 0x21 = `B`, 0x39 = `Z`, 0x3A = `a`, 0x54 = `あ`, 0xA5 = `ア`.
- Os 164 registros 0x13C..0x1DF tem exatamente o mesmo bitmap (uma barra de
  preenchimento 8x4) e **nenhum** deles aparece no `MSG.PAK` - sao os slots
  livres usados para os acentos.

---

## 6. ARM9

O ARM9 nao tem "arquivo de texto", mas tem tabelas de rotulos de UI, nomes de
Digimon, nomes de golpes e mensagens curtas gravadas como a mesma sequencia de
`u16` terminada em `0xFFFF`.

### 6.1 Heuristica

1. Ler o ARM9 (0x4000 + 0x12C018) e interpretar como `u16` LE.
2. Coletar corridas de codigos `<= 0x13B` terminadas em `0xFFFF`.
3. Manter corridas com 4-256 codigos, com pelo menos um caractere japones
   (0x54-0x13B), sem os codigos 0x0E/0x0F, sem caractere dominante
   (> 50% de repeticao quando aparece mais de 3 vezes) e com >= 30% de japones.
4. Agrupar candidatos com gap <= 0x2000.
5. Descartar cluster com menos de 10 corridas.
6. **Descartar cluster cuja razao de adjacencia seja < 0.5.**

O passo 6 e o filtro que separa texto de tabela binaria: no ARM9 as strings de
uma mesma tabela ficam encostadas (a proxima comeca exatamente depois do
terminador da anterior). Numeros medidos nas regioes candidatas:

| Regiao | Corridas | Razao de adjacencia | Veredito |
| --- | --- | --- | --- |
| 0xEF608-0xF4304 | 684 | 0,91 | texto |
| 0xFBAB2-0xFDB1A | 48 | 0,00 | tabela binaria (`... g2N`) |
| 0x100020-0x11411E | 2.406 | 0,84 | texto |
| 0x127F52-0x12B95E | 78 | 0,43 | tabela binaria (`ぶすを1...`) |
Sem o passo 6 saiam 3.216 candidatos, incluindo 126 linhas de lixo binario.

### 6.2 Resultado

- **3.090 rotulos** candidatos (2.209 textos unicos).
- Amostras legitimas: `しっちたい`, `ともだちのテイマー`, `ワイルド`,
  `デジミン400S`, `きおくチップ`, `クイックショット`, `ジュレイモン`,
  `せつぞくあいてを さがしています…`, `    (Bボタンでキャンセル)`.
- A ultima entrada (0x11411E, `すヅ..へヅ. `) parece residuo de tabela e deve ser
  ignorada na curadoria. Entradas isoladas legitimas existem (` のんき`,
  `エネルギー`), entao nao da para filtrar por isolamento.
- Ainda e heuristica: os 3.090 precisam de curadoria antes de virar traducao.

### 6.3 Limite para escrita

Os rotulos do ARM9 ficam entre o codigo compilado, sem folga. Alterar tamanho
exige realocar a tabela e corrigir ponteiros (ou patch in-place quando o texto
novo couber). Isso e **Fase 5** e exige aprovacao propria.

---

## 7. Escrita e repack (Fase 2)

Implementado em `src/tradutordgames/adapters/nds_write.py`; o `nds.py` continua
**somente leitura**.

### 7.1 Estrategia de `repack_rom`

| Item | Valor |
| --- | --- |
| Ultimo arquivo nomeado termina em | 0x39856C0 |
| Fim da ROM | 0x4000000 |
| Area livre no fim | 6.794.560 B, **toda 0xFF** (padding de dump) |
| Folga logo apos MSG.PAK | 308 B (0xFF ate SPR_ANM.PAK, 0x75B200) |
| Folga logo apos font00.ntt | 56 B (0xFF ate font00a.ntt) |

Passos:

1. copia a ROM inteira para o destino (a origem nunca e aberta para escrita) e
   fecha o arquivo antes de editar;
2. **in-place**: se o arquivo novo cabe no espaco do original mais a folga ate o
   proximo arquivo, e essa folga e padding uniforme (0x00/0xFF), regrava no
   mesmo offset - nenhum ponteiro do jogo muda;
3. **realocacao**: senao grava na area livre depois do ultimo arquivo
   (alinhamento 0x200) e atualiza a entrada da FAT;
4. recalcula o CRC16 do header (poly 0xA001, init 0xFFFF, refletido/LSB-first,
   sobre 0x00..0x15D, gravado LE em 0x15E) sempre que o header muda. O CRC
   original da ROM (0x4E0F) ja era invalido; o novo e valido.

### 7.2 Round-trip e fatia de teste

| Verificacao | Resultado |
| --- | --- |
| `NttFont.parse(fonte).build()` | identico aos 31.688 B originais |
| `MsgDocument.parse(MSG.PAK).build()` | identico aos 1.157.324 B originais |
| repack sem substituicoes | SHA-256 igual ao original (`a9278883...38e0fb`) |
| fatia `build/teste_acentos.nds` | fonte e MSG.PAK nos offsets originais, CRC 0x2E7B valido |
| strings alteradas por engano | 0 de 14.637 |

O `MsgDocument` guarda o trecho cru de cada string, entao terminadores
(0xFFFE/0xFFFF) e folgas internas de grupo sobrevivem ao round-trip. Ao editar
uma string o grupo inteiro e remontado: crescer uma string desloca os grupos
seguintes (o `MSG.PAK` da fatia cresceu 8 B, ainda dentro dos 308 B de folga,
entao ficou no mesmo offset).

### 7.3 Acentos PT-BR (26 glifos em 0x13C..0x155)

| Codigo | Char | Codigo | Char | Codigo | Char | Codigo | Char |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0x13C | Á | 0x143 | Ó | 0x14A | à | 0x151 | ô |
| 0x13D | À | 0x144 | Ô | 0x14B | â | 0x152 | õ |
| 0x13E | Â | 0x145 | Õ | 0x14C | ã | 0x153 | ú |
| 0x13F | Ã | 0x146 | Ú | 0x14D | é | 0x154 | ü |
| 0x140 | É | 0x147 | Ü | 0x14E | ê | 0x155 | ç |
| 0x141 | Ê | 0x148 | Ç | 0x14F | í | | |
| 0x142 | Í | 0x149 | á | 0x150 | ó | | |

- Acento desenhado em 2 linhas (o til em 2 linhas em onda, a cedilha 2 linhas
  abaixo da base), centralizado sobre a tinta do glifo base.
- Maiusculas recebem o acento nas linhas 1-2 (o topo do glifo e a linha 4);
  minusculas nas linhas 3-4.
- `i`/`í`: o pingo original (linhas 4-5) e apagado antes de desenhar o acento.
- Avanco minimo de 5 px para o acento nao encostar no caractere seguinte.
- `encode_text` aceita os acentos novos, os ASCII ja mapeados e os tokens
  `{BR}`, `{END}`, `{TERM}` e `{0xXXXX}`.
- `decode_codes(codes, glyphs)` agora aceita o mapa estendido, o que permite
  reler a ROM modificada com os acentos.

### 7.4 Conferencia visual

```powershell
py -3.14 -m tradutordgames.adapters.nds_write `
  --rom "<ROM>" --out build/teste_acentos.nds --accents `
  --set "39:0=AÇÃO: coração, pão, você, irmã, avô, Índio." `
  --png build/font_acentos.png --show
```

`build/font_acentos.png` traz os 26 glifos ampliados 4x em uma folha 16x2 para
conferencia. A string g39 i0 vai de dialogo japones para
`AÇÃO: coração, pão, você, irmã, avô, Índio.` e volta igual ao decodificar.

Escrever na ROM **original** continua proibido: o CLI so aceita um `--out`
diferente da origem e recusa sobrescrever.

---

## 8. Ferramenta e relatorio

Comandos (da raiz do repositorio):

```powershell
# extracao + relatorio (sem ARM9)
py -3.14 -m tradutordgames.adapters.nds --rom "<pasta ou .nds>" --out reports/nds_sunburst

# incluindo rotulos do ARM9
py -3.14 -m tradutordgames.adapters.nds --rom "<pasta ou .nds>" --out reports/nds_sunburst --arm9

# testes
py -3.14 -m pytest -q tests/test_adapter_nds.py tests/test_adapter_nds_write.py

# teste de integracao com a ROM real (opcional)
$env:TRADUTORDGAMES_NDS_ROM = "<caminho da ROM>"
py -3.14 -m pytest -q tests/test_adapter_nds.py tests/test_adapter_nds_write.py
```

Saidas em `reports/nds_sunburst/` (gitignored):

| Arquivo | Conteudo |
| --- | --- |
| `nds_scan.csv` | 17.635 linhas (14.545 MSG + 3.090 ARM9) |
| `nds_scan.jsonl` | mesma coisa + `context` (grupo, indice, offsets, terminador, codigos nao mapeados) |
| `nds_scan.summary.md` | resumo legivel |
| `nds_scan.manifest.json` | hash da ROM, contagens, lista de saidas |

O adapter segue o contrato dos outros (`detect`, `extract`, `metadata`) e se
registra como `"nds"` ao ser importado, entao `get_adapter("nds")` funciona como
para `renpy`, `kirikiri` e `wolfrpg`. Por padrao exporta so o `MSG.PAK`; o ARM9
entra com `--arm9` / `NdsAdapter(include_arm9=True)` porque ainda e heuristica.
O destino do relatorio e recusado se estiver dentro da pasta da ROM (ou contiver
ela), para nao escrever nada perto do jogo.

O CSV usa as mesmas colunas do pipeline (`item_id`, `status`, `file`, `line`,
`source_key`, `source`, `translated`, `notes`) para entrar no fluxo existente.
`status` sai como `needs_review`; `translated` vazio.

Testes: 23 casos no `tests/test_adapter_nds.py` (registro do adapter, FNT/FAT nos
dois modos, MSG.PAK, glifos, extracao, filtro de cluster do ARM9, relatorio,
recusa de destino dentro da pasta da ROM, ROM inalterada por hash), 39 casos no
`tests/test_adapter_nds_write.py` (fonte `.ntt`, acentos, `encode_text`,
`MsgDocument`, repack in-place/realocacao, checksum e tres testes contra a ROM
real, ativados por `TRADUTORDGAMES_NDS_ROM`) e 32 casos no
`tests/test_nds_translate.py` (mapa JSONL, validacao de tags/linhas/largura,
aplicacao, build em ROM sintetica, glifo extra `!` e um teste opt-in na ROM
real).

Gate do repositorio: `589 passed, 5 skipped, 1 xfailed, 40 subtests passed`.

---

## 9. Pendencias

1. **Kanji**: 48 codigos em uso (4.143 ocorrencias) como `{0xXXXX}`; identidade a
   fechar na traducao, por contexto.
2. **0xA4**: um caractere ainda nao identificado (aparece pouco).
3. **0x00F9-0x0100**: faixa mista - controle inline e alguns kanji. Separar
   exige olhar a fonte.
4. **Placeholders**: 471 `ずかん みしよう` + 64 `データ みにゅうりょく` nao devem
   entrar na traducao.
5. **Duplicatas**: 11.909 textos unicos para 14.545 strings - a memoria de
   traducao deve reaproveitar as repeticoes (quiz e dialogo repetem muito).
6. **ARM9**: curadoria dos 3.090 rotulos; descartar 0x11411E.
7. ~~**Fonte**: formato do `.ntt` a confirmar antes de desenhar acentos (Fase 2).~~
   Confirmado e implementado (secao 5.1 e secao 7).
8. **ARM9/fonte grande**: `font_b00.ntt` (16x16) e os rotulos do ARM9 ainda
   precisam de mapa/realocacao proprios (Fase 5).
9. **MSG.PAK realocado**: se a traducao crescer mais de 308 B, o `MSG.PAK` sai
   do offset 0x640800 e vai para a area livre. Ja aconteceu no primeiro lote
   (grupo 39): foi para `0x03985800` e a ROM carrega/reparseia sem erro. Falta
   confirmar no melonDS que nada no ARM9 aponta para o offset absoluto antigo.

## 10. Proximas fases (cada uma exige aprovacao)

| Fase | Entrega | Escreve na ROM? |
| --- | --- | --- |
| 2 | fonte com acentos PT-BR + repack com round-trip byte-identico | nao (so na copia de teste) - **concluida** |
| 3 | fatia vertical traduzida + ROM rodando no melonDS | sim, copia de teste |
| 4 | traducao em escala com TM e glossario | sim - **em andamento** |
| 5 | rotulos do ARM9 | sim |
| 6 | validacao final (jogo inteiro, checksums, regressao) | sim |

---

## 11. Fase 4: traducao em lote (em andamento)

### 11.1 Mapa de traducao

`translations/nds_sunburst/ptbr.jsonl`, um registro por string:

```json
{"group": 39, "index": 0, "jp": "...", "pt": "...", "status": "ok"}
```

- A chave e `(group, index)`, a mesma de `MsgDocument.entry`; reordenar o
  arquivo nao muda nada e a ultima ocorrencia de um par vence.
- `status`: `ok` (pronta), `review` (traduzida, pede releitura), `skip`
  (mantem o japones de proposito). O `jp` sempre vem da ROM.
- O arquivo e versionado; `build/` e `reports/` continuam gitignored.

### 11.2 Modulo `nds_translate`

`src/tradutordgames/adapters/nds_translate.py`, somente biblioteca padrao:

| Comando | Funcao |
| --- | --- |
| `export` | escreve as linhas de trabalho (`jp` + `pt` ja existente) |
| `check` | valida o mapa contra a ROM e mostra a cobertura (`--boxes`) |
| `build` | valida, aplica e grava a ROM nova em `--out` |

```powershell
py -3.14 -m tradutordgames.adapters.nds_translate check `
  --rom "<ROM>" --map translations\nds_sunburst\ptbr.jsonl --boxes

py -3.14 -m tradutordgames.adapters.nds_translate build `
  --rom "<ROM>" --map translations\nds_sunburst\ptbr.jsonl `
  --out build\nds_sunburst_ptbr.nds
```

Regras do `check` (todas bloqueantes; `build` aborta sem gravar arquivo):

1. **Tags de formato**: a sequencia de `{0xFFE9}`..`{0xFFF2}`, `{0x00F9}`..
   `{0x0100}`, `{BR}`, `{END}` e `{TERM}` precisa ser identica a do original.
   Kanji (`0x00F6`..`0x013B`) sao **texto**: podem ser omitidos ou trocados.
2. **Linhas**: `{BR}` nao pode aumentar em relacao ao original
   (`--max-extra-lines 0` por padrao).
3. **Largura**: cada linha ate 192 px, medidos com o avanco real da fonte;
   `{0xFFED}` reserva 48 px. A linha mais larga do MSG.PAK original tem 193 px.
4. **Glifos**: caractere sem glifo na fonte estendida e erro. A fonte original
   nao tem `!`, `?`, `~`, `;` nem aspas; tem `？`, `「」`, `〜`, `…`. O `!` ASCII
   e criado pelo build no slot extra `0x0156`, entao pode ser usado no texto. A
   pontuacao `！` fullwidth **nao existe** — ela e sempre erro.
5. **Espaco** sobrando nas pontas da linha e erro.

### 11.3 Lotes entregues

| Item | Lote 1 (g39) | Lote 2 (g40) | Lote 3 (g41) |
| --- | --- | --- | --- |
| Grupo | 39 (torneio/exames: Patamon, Farm Shop, examinadoras, Torneio Normal) | 40 (pos-torneio: alarme na CITY, virus, missao em Login Mountain, Aquilamon) | 41 (Loop Swamp, broker da Kuron Company, Register Jungle, controle mental do Newton, Light Fang x Night Crow) |
| Strings | 200 de 200 | 200 de 200 | 200 de 200 |
| `check` acumulado | `aprovadas 400, com erro 0` | `aprovadas 400, com erro 0` | `aprovadas 600, com erro 0` |
| ROM | `build/nds_sunburst_ptbr.nds` (67.108.864 B) | idem, regravada | idem, regravada |
| Diff | so o grupo 39 mudou (`[(39, 200)]`) | so 39 e 40 (`[(39, 200), (40, 200)]`) | so 39, 40 e 41 (`[(39, 200), (40, 200), (41, 200)]`) |
| Repack | fonte no mesmo offset; MSG.PAK realocado para `0x03985800` | mesma realocacao (o PAK novo cabe la) | mesma realocacao (o PAK novo cabe la) |
| Kana restante nos dialogos | medido em conjunto no lote 2 | 9027 -> 8827 strings | 8827 -> 8627 |

Decisoes de traducao do lote:

- Glossario fixo: Tamer, Farm, Farm Shop, DigiFarm PC, Light Fang, Night Crow,
  Tamer Points, Rank de Tamer, Torneio Normal, Grupo A/B, Sala de Espera LF/NC,
  Saguão do Coliseu, União.
- Nomes humanos em romaji legivel: Gurea, Julia, Sayo, Tonpei, Chita, Komachi,
  Newton, Punch, Guts, Palsa, Wanpi, Giselle, Litton, Ai; Digimon em ingles
  (Patamon, Tailmon, Monodramon, Kokuwamon, Ofanimon, ChaosDukemon, Aquilamon,
  Shisamon, Akatorimon).
- Tique do Patamon/Tailmon como `nya` / `nyari`; tique do Akatorimon como `co`.
- "Nick" mantido como esta no original (i4), com `status: review`.
- Mapa da secao 4.1 do documento confirmado nos tres lotes: `0x0137` = 用,
  `0x0124` = 日, `0x0132`+`0x0133` = 以上, `0x0115` = 技, `0x0114` = 育.
- Lote 3: nomes das areas conforme o ingles oficial do jogo — Loop Swamp,
  Register Jungle, Palette Amazon, Thriller Ruins, Shine Center, Shine W/S/N
  Area, Access Zone; itens `D-Word`, `M-D Word`, `P-D Word` (sempre com hifen
  e espaco, para nao estourar a linha).
- Lote 3: o broker da `Kuron Company` fala em registro informal ("me dê o
  negocio", "que droga〜"); o Gaiomon usa tom arcaico ("vós", "sois") por causa
  de `オヌシ` / `でゴザル`, e `セッシャ` fica como nome proprio "Setsusha".

### 11.4 Kanji decodificados no lote 2

A duvida do lote 1 (`{0x0109}{0x010A}{0x0113}` traduzido como "veterano") foi
resolvida por contexto, nao pelo bitmap 8x16 (pequeno demais para leitura
confiavel). Cruzando `g07 i087`, `g22 i015/i030` e `g01 i053/i061`:

| Codigos | Kanji | Sentido | Evidencia |
| --- | --- | --- | --- |
| `0x0107``0x0108` | 進化 | evolucao | `g22 i015` traz a leitura `(しんか)` |
| `0x012B``0x0108` | 退化 | regressao | `g22 i030` traz a leitura `(たいか)` |
| `0x0109``0x010A``0x0113` | 幼年体 | estagio bebe | `g07 i087` lista os estagios em ordem |
| `0x010B``0x010C``0x0112` | 成長期 | Rookie | `g01 i053` ("ate que estagio da para criar") |
| `0x010E``0x010F``0x0113` | 完全体 | Ultimate | `g01 i061` (limite seguinte) |
| `0x0110``0x0111``0x0113` | 究極体 | Mega | `g07 i087` (ultimo estagio) |
| `0x010F``0x0113` | 全体 | inteiro | `g40 i138` ("o Digital World inteiro") |
| `0x010E``0x010F` | 完全 | completamente | `g40 i091` ("completamente divididas") |
| `0x0118` | 人 | pessoa | `1{0x0118}で` = sozinho, `3{0x0118}` = tres pessoas |

Consequencias aplicadas:

- Estagios passaram a usar os nomes oficiais em ingles (In-Training, Rookie,
  Ultimate, Mega), coerentes com o resto do glossario de Digimon.
- O `i73` do grupo 39 foi corrigido no mapa (`veterano` -> `In-Training`) e
  regravado na ROM.
- Nenhum kanji ficou no texto final: os codigos `0x00F6..0x013B` sao texto e
  podem ser omitidos, como ja previa a regra 1 do `check`.
- Lote 3 confirmou o mapa em uso real: `0x010E``0x010F` (完全) em `g41 i009`
  ("nao da para destruir o arquivo por completo") e `0x0118` (人) em
  `g41 i038` ("o pessoal do Night Crow"), `i112` ("aquele par") e `i132`
  ("voces tres").

