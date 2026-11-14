import json
with open('translations/nds_sunburst/por_jp/g49.jsonl', encoding='utf-8') as f:
    for n, line in enumerate(f, 1):
        r = json.loads(line)
        if r['g'] == 49 and r['i'] == 23:
            print('Linha do arquivo:', n)
            print('PT:', r['pt'])
            break
