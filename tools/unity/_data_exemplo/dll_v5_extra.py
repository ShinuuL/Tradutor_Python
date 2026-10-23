"""(1) gera o dicionario extra da v5 (literais de log VISIVEIS que ficaram
congelados em bloco) e um dll_frozen_v5.json sem eles.

Uso: py -3.14 dll_v5_extra.py
"""
import json, hashlib, os

base = r'C:\Users\kinga\AppData\Local\Temp\opencode\gtrans'
fz_path = os.path.join(base, 'dll_frozen.json')
fz = json.load(open(fz_path, encoding='utf-8'))

_PARES_BASE = [
    # glifos de pontuacao ja corrigidos na v2 (dll_translations_v2_extra.json):
    # '）</color>' fecha a frase "<color=...>（当前: " -> ">(Current: "
    # '【' / '】' emolduram o nome no backlog (MessagePrinter.UpdateBacklogDisplay)
    ("）</color>", ")</color>"),
    ("【", "["),
    ("】", "]"),
]
_v2_extra = os.path.join(base, 'dll_translations_v2_extra.json')
if os.path.exists(_v2_extra):
    _e2 = json.load(open(_v2_extra, encoding='utf-8'))['translations']
    for k, v in _e2.items():
        if k not in dict(_PARES_BASE):
            _PARES_BASE.append((k, v))
    print('v2 extra incluido na v5:', len(_e2), 'entradas')

PARES = _PARES_BASE + [
    # painel de log de parametros (ParameterManager.ApplyDeltas / SetMoney / SetAffection / SetDependency)
    ("快捷动作: ", "Quick Action: "),
    ("使用物品: ", "Item Used: "),
    ("H技能解锁: ", "H Skill Unlocked: "),
    ("商店购买: {0} x{1}", "Shop purchase: {0} x{1}"),
    ("强制入睡（22点到达）:睡眠动作效果", "Forced sleep (reached 22:00): sleep action effects"),
    ("晚餐事件:未用餐惩罚", "Dinner event: no-meal penalty"),
    ("晚餐事件:用餐完成", "Dinner event: meal complete"),
    ("晚餐对话: ", "Dinner talk: "),
    ("洗澡按钮: 入浴完成", "Bath button: bath complete"),
    ("睡眠:预定体力恢复", "Sleep: scheduled stamina recovery"),
    ("每日任务:未达成", "Daily task: not met"),
    ("每日任务:达成", "Daily task: met"),
    ("每日注册人数评估:未达阈值", "Daily subscriber check: below threshold"),
    ("每日注册人数评估:达到阈值", "Daily subscriber check: threshold reached"),
    # ParameterManager.Initialize(rotulo)
    ("参数初始化", "Parameter initialization"),
    ("新游戏", "New Game"),
    ("体验版结束:返回标题", "Demo end: back to title"),
    ("设置UI: 返回标题", "Settings UI: back to title"),
    # avisos de live2d (ScenarioSceneController.LogLive2DParameterWarning)
    ("找不到Live2D参数: '", "Live2D parameter not found: '"),
    ("Live2D参数值无法作为数值读取: '", "Live2D parameter value is not numeric: '"),
    ("live2dParameters 的指定格式不正确: '", "live2dParameters format is invalid: '"),
    ("'。示例: Param29=1;Param30=0", "'. Example: Param29=1;Param30=0"),
    ("指定了 live2dParameters，但当前行没有显示 Live2D。请在相同行或前一行指定 live2dId。",
     "live2dParameters was specified, but this line does not show Live2D. Specify live2dId on the same line or the line before."),
    # rotulo de quota da HUD: GetQuotaLabel(index) devolve direto para a UI
    ("直播", "Stream"),
    # mensagem do mini-game de thumbnail (SnsThumbnailMiniGameController..ctor)
    ("太棒了！绝对会爆火的预感！", "Amazing! I have a feeling this is going to blow up"),
]

frozen_by_text = {}
for e in fz['frozen']:
    frozen_by_text.setdefault(e['text'], e)

_N_BASE = len(_PARES_BASE)
falt = [s for s, _ in PARES[_N_BASE:] if s not in frozen_by_text]
if falt:
    raise SystemExit('literais nao encontrados no dll_frozen.json: %r' % falt)

print('literais novos (rid / classe / evidencia):')
for s, d in PARES[_N_BASE:]:
    e = frozen_by_text[s]
    ev = ' | '.join(e.get('evidence', []))[:110]
    print(f'   rid={e.get("rid"):>6} [{e.get("class"):>3}] {s!r} -> {d!r}')
    print(f'        ev: {ev}')

extra = {
    'schema': 1,
    'generated_by': 'dll v5 (PARTE 7): literais de log/rotulo VISIVEIS que a v4 congelou em bloco',
    'motivo': [
        'A classe "log" foi congelada em bloco na v4 (163 sao Debug.Log*, invisiveis),',
        'mas 14 deles sao passados a ParameterManager.ApplyDeltas/SetMoney/SetAffection/',
        'SetDependency e 4 a ParameterManager.Initialize: esse texto e renderizado no painel',
        'de log de acoes da HUD. 5 avisos de live2d vao para o log na tela por',
        'LogLive2DParameterWarning. "直播" e rotulo de quota devolvido por',
        'MainHudController.GetQuotaLabel (switch de int -> ldstr; ret) e valor do dicionario',
        'de ActionLabelResolver: display puro, nenhum site compara a string.',
        '"太棒了！..." e mensagem de comentario de fa (por isso o campo homonimo no level4 ja',
        'foi traduzido) montada no ctor do SnsThumbnailMiniGameController.',
    ],
    'translations': dict(PARES),
}
json.dump(extra, open(os.path.join(base, 'dll_translations_v5_extra.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

textos = {s for s, _ in PARES}
fzv5 = dict(fz)
fzv5['frozen'] = [e for e in fz['frozen'] if e['text'] not in textos]
fzv5['frozen_total'] = len(fzv5['frozen'])
fzv5['counts'] = dict(fz['counts'])
fzv5['generated_by'] = 'dll_frozen v5: sem os 26 literais visiveis que passaram a ser traduzidos'
json.dump(fzv5, open(os.path.join(base, 'dll_frozen_v5.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

print('\nextra:', len(PARES), 'entradas -> dll_translations_v5_extra.json')
print('frozen: 197 ->', fzv5['frozen_total'], '-> dll_frozen_v5.json')

# guarda: md5 do original de trabalho
ORIG = os.path.join(base, 'dlltest', 'Assembly-CSharp.orig.dll')
m = hashlib.md5(open(ORIG, 'rb').read()).hexdigest().upper()
print('Assembly-CSharp.orig.dll md5', m, 'OK' if m == '87D2CDB619436199C061290550C92E15' else 'DIVERGENTE!')
