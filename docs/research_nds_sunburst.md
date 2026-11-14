# Pesquisa: Digimon Story - Sunburst (NDS, JP Rev 1)

Etapa 2 do plano de traducao. Este documento fecha tres duvidas que travavam a
producao em escala:

1. o que a documentacao oficial (GBATEK/Nitro) garante sobre o container;
2. qual e a terminologia oficial em ingles (para o glossario nao ser inventado);
3. qual e a identidade dos 48 codigos de kanji/simbolo usados no `MSG.PAK`.

Tudo foi medido na ROM real em modo somente leitura. Nenhum arquivo do jogo foi
alterado e nenhum codigo-fonte do projeto foi modificado nesta etapa.

**ROM analisada**

| Campo | Valor |
| --- | --- |
| Arquivo | `Digimon Story - Sunburst (Japan) (Rev 1).nds` |
| Tamanho | 67.108.864 B (64 MiB) |
| Titulo interno | `DSTORY2_SUN_` |
| Gamecode | `A3VJ` (`J` = destino Japao) |
| Makercode | `AF` |
| Unitcode | `00` (NDS puro) |

---

## 1. GBATEK / Nitro: o que esta confirmado na documentacao

Fonte primaria: GBATEK (Martin Korth). Todas as afirmacoes abaixo foram
conferidas no texto oficial e depois medidas nesta ROM.

### 1.1 Cabecalho do cartucho (medido)

| Offset | Campo GBATEK | Valor nesta ROM |
| --- | --- | --- |
| `0x000` | Game Title (12 B) | `DSTORY2_SUN_` |
| `0x00C` | Gamecode | `A3VJ` |
| `0x010` | Makercode | `AF` |
| `0x012` | Unitcode | `00` |
| `0x014` | Devicecapacity (`128KB SHL nn`) | `0x09` -> 64 MiB |
| `0x020` | ARM9 rom_offset | `0x004000` |
| `0x024` | ARM9 entry_address | `0x02000800` |
| `0x028` | ARM9 ram_address | `0x02000000` |
| `0x02C` | ARM9 size | `0x12C018` |
| `0x030` | ARM7 rom_offset | `0x27A000` |
| `0x038` | ARM7 ram_address | `0x02380000` |
| `0x03C` | ARM7 size | `0x0289C0` |
| `0x040` | FNT offset / `0x044` size | `0x2A2A00` / `0x10C29` |
| `0x048` | FAT offset / `0x04C` size | `0x2B3800` / `0x15540` |
| `0x050` | OVT9 offset / `0x054` size | `0x130200` / `0x240` |
| `0x058` | OVT7 offset / `0x05C` size | `0` / `0` (nao existe) |
| `0x068` | Icon/Title offset | `0x2C8E00` |
| `0x080` | Total Used ROM size | `0x039856C0` (60.315.328 B) |
| `0x084` | ROM Header Size | `0x4000` |
| `0x15C` | Nintendo Logo Checksum | `0xCF56` (= constante fixa) |
| `0x15E` | Header Checksum | `0x4E0F` |

### 1.2 FAT: `End address = Start + Len` (correcao de premissa)

GBATEK documenta a entrada da FAT como **dois enderecos**, nao
`offset + tamanho`:

```
00h  4   Start address (originated at IMG base)
04h  4   End address   (Start+Len)
```

- Consequencia: o modo "offset final" que o adapter detecta
  (`fat_end_offsets = True`) **e o formato padrao**, e nao uma anomalia deste
  jogo. O fallback que interpreta o campo como tamanho existe para dumps
  atipicos, mas o caminho normal e o de end address.
- Medido: 10.920 entradas na FAT, 10.902 arquivos nomeados no Nitro FS.
- Os 18 arquivos sem nome sao exatamente os **overlays**: o menor `file_id`
  nomeado no FNT e 18, e a OVT aponta para `File ID 0..17`. Ou seja, overlay
  nao tem nome no Nitro FS e so e alcancavel pela tabela de overlay — o que
  fecha a conta `10.902 + 18 = 10.920`.
- Isso explica por que o `nds.py` ja acerta esta ROM: a deteccao "todos os
  segundos campos >= offset" cai sempre em `end offset` aqui.

### 1.3 FNT: arvore de nomes

- Main table: 8 B por diretorio (`offset` u32, `first file ID` u16, e no
  primeiro registro `total de diretorios` u16 / nos demais `parent ID` u16).
- Sub-tabelas: `Type/Length` (bit 7 = subdiretorio), nome ASCII 20h..7Eh sem
  terminador, e para subdiretorios um u16 com o ID (`F001h..FFFFh`).
- File IDs sao atribuidos em ordem crescente a partir do `first file ID` do
  diretorio, o que amarra FNT -> FAT sem ponteiro explicito.
- O parser do projeto segue essa estrutura e valida ciclos/profundidade.

### 1.4 OVT (overlays): 18 entradas, carregamento sob demanda

Layout documentado (32 B por entrada): `Overlay ID`, `RAM Address`,
`RAM Size`, `BSS Size`, `sinit start`, `sinit end`, `File ID`, `Reserved`.

| Overlay ID | File ID | RAM base | RAM size |
| --- | --- | --- | --- |
| 0 | 0 | `0x021F3000` | `0x0198E0` |
| 1 | 1 | `0x021F3000` | `0x00D000` |
| 2..5 | 2..5 | `0x02220880` | `0x02EA80` / `0x029700` / `0x05BC40` / `0x000020` |
| 6..9 | 6..9 | `0x0227C4C0` | `0x014D00` / `0x0208E0` / `0x0129A0` / `0x00CF20` |
| 10..17 | 10..17 | `0x0229D2C0` | `0x000020` .. `0x006AA0` |

- As RAM bases se repetem dentro de cada grupo: e o padrao de overlay
  carregado por demanda (so um do grupo fica residente por vez).
- Nenhuma das 18 entradas corresponde ao `MSG.PAK` (file_id 22). Ou seja, o
  texto **nao** esta em overlay: esta no Nitro FS, acessivel por file_id.

### 1.5 CRC-16 do cabecalho: `nitro_crc16` esta com o polinomio errado

GBATEK, `GetCRC16` (SWI 0Eh): tabela `C0C1h, C181h, C301h, C601h, CC01h,
D801h, F001h, A001h` com deslocamento **a direita** — ou seja, o polinomio
refletido `0xA001`, com CRC inicial `0xFFFF`.

Teste nos dois ROMs disponiveis:

| ROM | CRC gravado em `0x15E` | poly `0xA001`, init `0xFFFF` | poly `0x1021`, init `0xFFFF` (codigo antigo, corrigido) |
| --- | --- | --- | --- |
| Sunburst (JP Rev 1) | `0x4E0F` | `0x4E0F` ✔ | `0x2E7B` ✘ |
| Digimon World DS (USA) | `0xAC46` | `0xAC46` ✔ | `0xB90F` ✘ |

- `nds_write.nitro_crc16` agora usa `0xA001` refletido (LSB-first), init `0xFFFF`.
- O valor gerado bate com o campo do cabecalho em **ambos** os ROMs.
- Corrigido na Etapa 3 do plano de traducao.

### 1.6 Existe limite de 64 MiB? (hipotese, nao confirmado)

- O cabecalho guarda a capacidade em **1 byte** (`Devicecapacity`), com a regra
  `Chipsize = 128KB SHL nn`. `nn = 9` -> 64 MiB; `nn = 10` -> 128 MiB.
- GBATEK **nao** documenta um teto de tamanho de ROM para o formato NitroROM.
  O que existe e a janela de leitura do Slot-1 (128 MB) e o limite de
  `ARM9 size` (max `3BFE00h`).
- Portanto: **nao ha base documental** para afirmar "limite de 64 MiB". O que
  se pode afirmar e que este cartucho e de 64 MiB e que o campo de capacidade
  comporta valores maiores. Tratar como hipotese ate achar ROM Nitro > 64 MiB
  para conferir.

---

## 2. Terminologia oficial em ingles

Fonte: Wikimon, que documenta **o mesmo jogo** (`Digimon World Dawn` e o nome
ocidental de Sunburst; `Moonlight` = Moonlight). O campo `Dub:` das paginas da
o termo oficial.

> Por que nao ler o texto do ROM USA: o `Digimon World DS (USA)` usa
> substituicao sobre a **propria** ordem de glifos (so 168 dos 480 slots batem
> com a fonte japonesa, e esses sao justamente os de preenchimento). Decodificar
> o texto dele exige um mapa de glifos proprio — item aberto, fora do escopo
> desta etapa. Por isso a fonte e a documentacao, nao o dump.

### 2.1 Estagios de evolucao

| Codigos no `MSG.PAK` | Japones | Nome oficial (JP) | Dub oficial |
| --- | --- | --- | --- |
| `0x0109 0x010A 0x0112` | 幼年期 | Baby II | **In-Training** |
| `0x010B 0x010C 0x0112` | 成長期 | Child | **Rookie** |
| `0x010B 0x010D 0x0112` | 成熟期 | Adult | **Champion** |
| `0x010E 0x010F 0x0113` | 完全体 | Perfect | **Ultimate** |
| `0x0110 0x0111 0x0113` | 究極体 | Ultimate | **Mega** |

Observacao: o jogo usa 幼年期 para o segundo estagio de bebe (Baby II). O
primeiro (`幼年期Ⅰ`) nao aparece nas mensagens.

### 2.2 Areas (mapa)

| Japones no jogo | Ingles oficial |
| --- | --- |
| ダークムーンCITY | Dark Moon City |
| シャインCITY | Shine City |
| デジコロシアム | Digi Colosseum |
| アクセスグレイシャー | Access Glacier |
| カオスブレイン | Chaos Brain |
| ハイライトヘブン | Highlight Heaven |
| リミットバレー | Limit Valley |
| ログインマウンテン | Log-in Mountain |
| ループスワンプ | Loop Swamp |
| マクロシー | Macro Sea |
| パレットアマゾン | Palette Amazon |
| プロキシアイランド | Proxy Island |
| レジスタジャングル | Register Jungle |
| シャドウヘル | Shadow Hell |
| タスクキャニオン | Task Canyon |
| スリラールインズ | Thriller Ruins |
| トランスフィールド | Trance Field |
| アンダーグラウンドトンネル | Underground Tunnel |

### 2.3 Organizacoes, sistemas e termos

| Japones | Ingles oficial |
| --- | --- |
| ライトファング (`Lファング`) | Light Fang |
| ナイトクロウ | Night Claw |
| デジヴァイスバースト | Digivice Burst |
| ファーム島 | DigiFarm |
| テイマーユニオン | Tamer Union |
| YMIR計画 | YMIR Project |
| クロノデータ | Chrono Data |
| クーロン社 | Kowloon Co. |

### 2.4 Personagens

| Japones | Ingles oficial |
| --- | --- |
| コウ | Koh |
| サヨ | Sayo |
| グレア | Glare |
| ジュリア | Julia |
| オファニモン | Ophanimon |
| リットン | Litton |
| アヌビモン | Anubimon |
| ルナモン | Lunamon |
| コロナモン | Coronamon |
| カオスデュークモン | ChaosGallantmon |
| ライゴウ | Raigo |
| ザンバモン | Zanbamon |
| ガイオウモン | Gaioumon |

### 2.5 Divergencias com o glossario dos lotes 1-3 (decisao do dev)

Contagem real no arquivo `translations/nds_sunburst/ptbr.jsonl`:

| No arquivo hoje | Ocorrencias | Oficial | Acao |
| --- | --- | --- | --- |
| `Night Crow` | 55 | Night Claw | **decisao do dev** (troca em massa) |
| `Shine Center` | 6 | Shine City | decisao do dev |
| `Shine City` | 4 | Shine City | manter |
| `Access Zone` | 4 | Access Glacier | decisao do dev |
| `Login Mountain` | 8 | Log-in Mountain | decisao do dev |
| `Darkmoon` | 9 | Dark Moon City | decisao do dev |
| `Tailmon` | 4 | Gatomon | decisao do dev |
| `Ofanimon` | 10 | Ophanimon | decisao do dev |
| `ChaosDukemon` | 1 | ChaosGallantmon | decisao do dev |
| `Shisamon` | 2 | Seasarmon | decisao do dev |
| `Light Fang` | 41 | Light Fang | ja correto |
| `DigiFarm` | 4 | DigiFarm | ja correto |
| `Sayo` / `Julia` / `Anubimon` / `Litton` | 11 / 7 / 4 / 3 | idem | ja correto |

Ponto de atencao: `Shine Center` e `Shine City` convivem no mesmo arquivo.
Nao e divergencia de fonte, e inconsistencia interna do lote — precisa de uma
passada de normalizacao unica.

Nada disso foi alterado nesta etapa: sao **decisoes de glossario** e o
`AGENTS.md` exige aprovacao do dev para mexer em traducao ja entregue.

---

## 3. Os 48 codigos de `0x00F6..0x013B`

### 3.1 Metodo (por que este numero e confiavel)

- Varredura do `MSG.PAK` inteiro (`dat/MSG.PAK`, file_id 22, offset `0x640800`,
  1.157.324 B): 99 grupos, 14.637 strings (14.545 nao vazias), 11.910 textos
  unicos.
- Strings que contem ao menos um codigo da faixa: **2.186**.
- Ocorrencias totais: **4.143** em exatamente **48** codigos distintos. A soma
  da coluna "Ocorr." da tabela abaixo fecha em 4.143.
- Identificacao por **contexto** (frase japonesa completa, com a leitura em
  kana quando o jogo fornece, ex. `(しんか)`, `(たいか)`), com o **bitmap 8x16**
  usado como confirmacao nos casos simples (人, 日, 水, 火, 体).
- Leitura confirmada em KANJIDIC/Jisho apenas para conferir a leitura, nunca
  para adivinhar o codigo.

### 3.2 Tabela completa

| Codigo | Ocorr. | Identidade | Evidencia (trecho real) |
| --- | --- | --- | --- |
| `0x00F9` | 35 | `、` meia-largura (adv 3) | traco diagonal no quadrante inferior esquerdo; virgula no meio da frase: `このなかでは{0x00F9}フシギなチカラが` |
| `0x00FA` | 246 | `。` meia-largura (adv 4) | anel pequeno; `オレのつくったきょくだ{0x00FA}` |
| `0x00FB` | 18 | `♥` (adv 8) | bitmap de coracao; `うれしいニャ〜{0x00FB}` |
| `0x00FC` | 48 | `♪` (adv 8) | bitmap de nota musical; `ル〜 ル〜ルル〜{0x00FC}` |
| `0x00FD` | 416 | separador/bullet (adv 8) | sempre como `{0xFFEE}{0x00FD}こてい{0xFFEE}` = `【・固定】`, `{0xFFEE}{0x00FD}2かい{0x00FD}マヒ{0xFFEE}`, e como marcador de item de menu |
| `0x00FE` | 13 | conector 進化 / 退化 | 12 de 13 em `{0x0107}{0x0108}{0x00FE}{0x012B}{0x0108}` = `進化?退化` |
| `0x00FF` | 1 | nao usado (glifo solto) | so em `g04 i131` (letra de musica sem sentido) |
| `0x0100` | 1 | nao usado (glifo solto) | idem |
| `0x0107` | 278 | **進** | `うえのランクに{0x0107}まないと`; `(しんか)` |
| `0x0108` | 354 | **化** | `{0x0107}{0x0108}できるようになったの` |
| `0x0109` | 18 | **幼** | `{0x0109}{0x010A}{0x0112}` = 幼年期 |
| `0x010A` | 22 | **年** | idem; `{0x010D}{0x010A}{0x0112}` = 熟年期 (distrator de quiz) |
| `0x010B` | 80 | **成** | `{0x010B}{0x010C}{0x0112}` = 成長期 |
| `0x010C` | 72 | **長** | idem |
| `0x010D` | 13 | **熟** | `{0x010B}{0x010D}{0x0112}` = 成熟期 |
| `0x010E` | 43 | **完** | `{0x010E}{0x010F}{0x0113}` = 完全体 |
| `0x010F` | 72 | **全** | idem; `{0x010F}{0x0113}` = 全体 |
| `0x0110` | 49 | **究** | `{0x0110}{0x0111}{0x0113}` = 究極体 |
| `0x0111` | 51 | **極** | idem; `{0x0110}{0x0111}の せんたく` |
| `0x0112` | 46 | **期** | 幼年期 / 成長期 / 成熟期 |
| `0x0113` | 238 | **体** | 完全体 / 究極体; `ぜんぶで{N}{0x0113}だね` (contador de individuos) |
| `0x0114` | 156 | **育** | `{0x0114}てられるデジモンは` = 育てられる |
| `0x0115` | 101 | **技** | `まぼろしの{0x0115}で`; `ひっさつ{0x0115}` = 必殺技 |
| `0x0118` | 74 | **人** | `じょうはんしんが {0x0118}で` = 上半身が人で; `{0x0118}がた` |
| `0x0119` | 8 | **匹** (hipotese forte) | `8{0x0119}まで {0x0114}てられるよ`; `3{0x0119}のドルガモン`; bitmap = 匚 com 儿 |
| `0x011C` | 21 | **超** | `{0x011C}こうそくスピード` = 超高速; `{0x011C}ぜつ` = 超絶 |
| `0x011D` | 6 | **率** (hipotese forte) | `{0x010B}{0x010C}{0x011D}が{0x0133}{0x0134}する` = 成長率が上下する |
| `0x011E` | 46 | **火** | `{0x011E}ぞくせいワザ` + `ホノオのチカラで...{0x011E}ていこうち` |
| `0x011F` | 39 | **雷** | `{0x011F}ぞくせい` + `デンキのチカラで` |
| `0x0120` | 48 | **風** | `{0x0120}ぞくせい` + `カゼのチカラで` |
| `0x0121` | 84 | **水** | `{0x0121}ぞくせい` + `ミズのチカラで` |
| `0x0122` | 39 | **聖** | `{0x0122}なるやっきょう`; `{0x0122}なるデジモン`; `{0x0122}じゅう` |
| `0x0123` | 51 | **闇** | `{0x0123}ぞくせい` + `ヤミのチカラで` |
| `0x0124` | 45 | **日** | `5{0x0124}に1かいは`; `1{0x0124}の エサ` |
| `0x0126` | 2 | **別** (hipotese) | menu de debug: `2 {0x0126}バージョン(SUN)`; bitmap tem o `刂` a direita |
| `0x012B` | 64 | **退** | `{0x012B}{0x0108}` = 退化, com a leitura `(たいか)` no proprio texto |
| `0x012C` | 5 | **装** | `{0x012C}{0x012D}することができます` = 装備する |
| `0x012D` | 7 | **備** | `{0x0115}の{0x012C}{0x012D}レベル` |
| `0x012E` | 12 | **誕** | `とつぜんへんいを おこして {0x012E}{0x012F}した` = 誕生した |
| `0x012F` | 52 | **生** | `{0x012F}まれたと いわれている` = 生まれた |
| `0x0132` | 288 | **以** | `これ{0x0132}{0x0133}の とっくんは` = これ以上 |
| `0x0133` | 505 | **上** | 以上; `パラメータを{0x0133}げたり` = 上げたり |
| `0x0134` | 9 | **下** | `パラメータを{0x0134}げたり` = 下げたり; `{0x0113}の{0x0134}に` |
| `0x0137` | 218 | **島** | `ファーム{0x0137}` = ファーム島; `ベーシック{0x0137}`; `ファーム{0x0137}カード` |
| `0x0138` | 57 | **光** | `ヒカリのチカラで...{0x0138}ていこうち`; `{0x0138}ぞくせい` |
| `0x0139` | 33 | **獣** | `ケモノのチカラで...{0x0139}ていこうち` |
| `0x013A` | 33 | **機** | `キカイのチカラで...{0x013A}ていこうち` |
| `0x013B` | 26 | `×` (marca de debug) | bitmap = X de duas diagonais; marca passos **nao** concluidos: `パルサのでむかえ{0x013B}` vs `...OK` |

A faixa `0x00F6..0x013B` tem 70 slots na fonte; **22 nunca aparecem** no
`MSG.PAK` e ficam fora da tabela: `0x00F6-0x00F8`, `0x0101-0x0106`,
`0x0116-0x0117`, `0x011A-0x011B`, `0x0125`, `0x0127-0x012A`, `0x0130-0x0131`,
`0x0135-0x0136`. Sao glifos desenhados mas nao usados — nao precisam de mapa.

### 3.3 Correcoes em relacao a `investigation_nds_sunburst.md`

| Onde | Antes | Agora | Base |
| --- | --- | --- | --- |
| 11.4 | `0x0109 0x010A 0x0113` = 幼年**体** | `0x0109 0x010A 0x0112` = 幼年**期** | `0x0112` aparece em 成長期/成熟期 (期) e `0x0113` em 完全体/究極体 (体) |
| 4.2 | `0x0121` = 属**性** | `0x0121` = **水** | `{0x0121}ぞくせいワザ` e a mesma frase em `g12` traz `ミズのチカラで` |
| 4.2 | `0x0137` sem identificacao | **島** | `ファーム島`, `ベーシック島`, `ファーム島カード` |
| 4.1 | `0x00F9-0x0100` = "controles inline" | sao **glifos visiveis** (pontuacao/simbolo) | bitmaps com avanco 3/4/8 px; nada de controle |
| 4.1 | 0xF6..0x13B "muitos sem identificacao" | 48 codigos: 42 confirmados, 4 hipoteses, 2 glifos nao usados | tabela 3.2 |

Impacto na traducao entregue: **nenhum**. Os lotes 1-3 ja omitiam esses codigos
do texto final, e a troca 幼年体 -> 幼年期 nao muda o termo ingles usado
(In-Training).

---

## 4. Casos especiais: `0xA4` e vizinhos

### 4.1 `0xA4` = わ rebaixado (particula final)

- 13 ocorrencias, **todas** em fim de frase, no mesmo padrao:
  `...しあわせです{0x00A4}`, `...さわぎです{0x00A4}ね`,
  `...しないとです{0x00A4}`, `...いいコなのです{0x00A4}`.
- Bitmap: identico ao de `0x7F` (わ), deslocado **3 linhas para baixo**
  (as linhas 6-12 de `0xA4` sao as linhas 3-9 de `0x7F`), avanco 8.
- Leitura: `ですわ` — o jogo desenha a particula final menor/rebaixada em vez
  de usar o わ normal. Fecha o buraco da faixa `0x9B-0xA4` (kana pequeno).

### 4.2 `0x00F9..0x0100`: glifos, nao controle

- Os quatro primeiros tem bitmap de pontuacao/simbolo e avanco curto ou 8 px:
  `0xF9` = `、` (3 px), `0xFA` = `。` (4 px), `0xFB` = `♥` (8 px),
  `0xFC` = `♪` (8 px).
- `0xFD` e `0xFE` sao separador/conector visiveis (ver 3.2). Nenhum deles
  carrega operando: nao ha codigo de controle de comprimento variavel nesta
  faixa.
- `0xFF` e `0x100` aparecem **uma vez cada**, na mesma string de uma musica
  sem sentido (`g04 i131`: `{0x00FF}{0x0100}{0x00FE}{0x00FD}〜{0x00FC}`).
  Sao glifos nao usados pelo jogo — tratar como "nao mapeado", nao como
  controle.
- Consequencia pratica: a faixa pode ser tratada como texto normal (omitida ou
  transliterada), e nao como markup que precise ser preservado byte a byte.

---

## 5. Confirmado vs Hipotese

### Confirmado (documentacao oficial + medicao)

- FAT = `Start address` / `End address (Start+Len)`; `fat_end_offsets` e o
  caso normal, nao excecao.
- `Devicecapacity` = `128KB SHL nn`; `0x09` = 64 MiB; `0x15C` = `0xCF56`.
- Header checksum = CRC-16 poly `0xA001`, init `0xFFFF`, sobre `[0x000..0x15D]`
  — validado nos dois ROMs; `nitro_crc16` ja usa `0xA001` (corrigido).
- OVT = 32 B por entrada, 8 campos na ordem documentada; 18 overlays, nenhum
  contendo o `MSG.PAK`.
- 48 codigos distintos em `0x00F6..0x013B`, 4.143 ocorrencias, 2.186 strings.
- Identidade confirmada de 42 dos 48 codigos (tabela 3.2), com pelo menos uma
  frase completa de evidencia cada; 4 seguem como hipotese e 2 sao glifos nao
  usados pelo jogo.
- `0xA4` = わ rebaixado (`ですわ`).
- Estagios, areas, organizacoes e personagens da secao 2 (fonte Wikimon).

### Hipotese (precisa de mais evidencia)

- **`0x0119` = 匹**: contexto de contagem e bitmap compativel, mas 匹 e um
  kanji complexo demais para 8x16 confirmar.
- **`0x0126` = 別**: so 2 ocorrencias, ambas em menu de debug; o `刂` a direita
  no bitmap ajuda, mas nao fecha.
- **`0x00FD`**: funcao de separador/bullet esta clara pelo uso; a identidade do
  desenho (barra horizontal com haste superior e base alargada) nao foi
  fechada.
- **`0x00FE`**: e o conector em `進化?退化`; se e `と`, `・` ou `＆` nao foi
  determinado.
- **Sem limite de 64 MiB no formato**: GBATEK nao documenta teto de tamanho de
  ROM Nitro; nao achei ROM Nitro > 64 MiB para testar.
- **Glossario em ingles**: os nomes vem da documentacao do jogo irmao
  (Dawn/Sunburst), nao de leitura do ROM USA. O ROM USA continua ilegivel sem
  mapa de glifos proprio.

### Nao encontrado (vale registrar)

- Nenhuma tabela de fonte, patch ou projeto publico para Sunburst/Moonlight
  (busca na API do GitHub por "digimon sunburst" e "digimon moonlight
  translation": 0 resultados).
- Nenhuma traducao fan em portugues localizada para usar como referencia.

---

## Fontes

Documentacao oficial (GBATEK, Martin Korth):

- Cabecalho do cartucho (campos, `Devicecapacity`, `0x15C`, `0x15E`):
  <https://problemkaputt.de/gbatek-ds-cartridge-header.htm>
- NitroROM / NitroARC (FAT, FNT, OVT, NARC):
  <https://problemkaputt.de/gbatek-ds-cartridge-nitrorom-and-nitroarc-file-systems.htm>
- `GetCRC16` (SWI 0Eh, tabela `A001h`, init `FFFFh`):
  <https://problemkaputt.de/gbatek-bios-misc-functions.htm>

Terminologia oficial:

- `Digimon World Dawn` (= Sunburst) — areas, organizacoes, termos e personagens:
  <https://wikimon.net/Digimon_World_Dawn>
- `Level` — mapa 幼年期/成長期/成熟期/完全体/究極体 -> dub:
  <https://wikimon.net/Level>
- Divergencias de dub conferidas nas paginas individuais:
  <https://wikimon.net/Gatomon>,
  <https://wikimon.net/Ophanimon>,
  <https://wikimon.net/ChaosGallantmon>,
  <https://wikimon.net/Seasarmon>

Conferencia de leitura de kanji:

- <https://jisho.org> (API `https://jisho.org/api/v1/search/words?keyword=...`)

Medicoes proprias (somente leitura, nesta etapa):

- `src/tradutordgames/adapters/nds.py` — `NdsRom.load`, `parse_msg_pak`,
  `decode_codes`
- `src/tradutordgames/adapters/nds_write.py` — `NttFont.parse`, `glyph().pixel`
- `translations/nds_sunburst/ptbr.jsonl` — contagem de divergencias de glossario
- `reports/nds_sunburst/nds_scan.manifest.json` — hash e contagens da ROM
