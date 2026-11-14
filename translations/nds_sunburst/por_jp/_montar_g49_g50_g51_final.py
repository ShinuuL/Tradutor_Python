import json, pathlib, re

def mount_group(g, require_jp_match=False):
    # Carregar unicos para este grupo: {i: jp}
    unicos = {}
    for line in pathlib.Path('reports/nds_sunburst/unicos.jsonl').read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r['g'] == g:
            unicos[r['i']] = r['jp']

    todos = {}           # i -> pt
    skipped_no_jp = 0    # indices no TSV que nao estao no unicos
    skipped_chinese = 0  # texto chines ignorado
    three_col = 0        # linhas 3-colunas

    for f in sorted(pathlib.Path('translations/nds_sunburst/por_jp').glob(f'_g{g}_*.tsv')):
        for l in f.read_text(encoding='utf-8').splitlines():
            if not l.strip() or '|' not in l:
                continue
            parts = l.split('|')
            idx_str = parts[0]
            m = re.match(r'i(\d+)', idx_str)
            if not m:
                continue
            i = int(m.group(1))

            # Verificar se o indice existe no unicos
            if i not in unicos:
                skipped_no_jp += 1
                continue

            if len(parts) >= 3:
                # 3 colunas: idx|JP|PT — usar coluna 3 como PT
                pt = parts[2]
                three_col += 1
                if require_jp_match:
                    jp_in_tsv = parts[1]
                    if jp_in_tsv != unicos[i]:
                        continue  # JP nao confere, pular
            elif len(parts) == 2:
                # 2 colunas: idx|content
                content = parts[1]
                has_kana = any(0x3040 <= ord(c) <= 0x30FF for c in content)
                has_kanji = any(0x4E00 <= ord(c) <= 0x9FFF for c in content)
                if has_kana:
                    continue  # texto japones na coluna PT
                if has_kanji and not has_kana:
                    skipped_chinese += 1
                    continue  # provavelmente chines
                pt = content
            else:
                continue

            pt = pt.replace('|', '︳').replace('>', '').replace('{', '').replace('}', '').replace('的', '').replace('?', '？')
            todos[i] = pt

    lotes = []
    unicos_not_in_tsv = []
    for i in sorted(unicos.keys()):
        if i in todos:
            lotes.append({'g': g, 'i': i, 'jp': unicos[i], 'pt': todos[i]})
        else:
            unicos_not_in_tsv.append(i)

    lotes.sort(key=lambda r: r['i'])
    out = pathlib.Path(f'translations/nds_sunburst/por_jp/g{g}.jsonl')
    out.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in lotes) + '\n', encoding='utf-8')
    print(f'=== g{g}: montado {len(lotes)} de {len(unicos)} entradas ===')
    print(f'  TSVs 3-coluna: {three_col}')
    print(f'  indices TSV nao no unicos: {skipped_no_jp}')
    print(f'  texto chines ignorado: {skipped_chinese}')
    print(f'  unicos sem traducao no TSV: {len(unicos_not_in_tsv)} -> {unicos_not_in_tsv[:30]}')
    return len(lotes), len(unicos), unicos_not_in_tsv

for g in [49, 50, 51]:
    mount_group(g)
