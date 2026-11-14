"""Per-texture redraw jobs: label rects, styles, translations.

rect = (x0, y0, x1, y1) search window for the original glyphs (must exclude icons/frames).
align: center | left | right | bbox-left | bbox-right  (bbox-* = use detected glyph box edge)
"""

JOBS = {
    # ---- popup Yes / No (pink pill) ----------------------------------------
    'resources.assets:33': dict(labels=[dict(en='Yes', rect=(150, 22, 245, 100), style='marker')]),
    'resources.assets:292': dict(labels=[dict(en='No', rect=(150, 22, 245, 100), style='marker')]),

    # ---- big activity buttons 394x196 (icon + 2 chars) ---------------------
    **{k: dict(labels=[dict(en=t, rect=(168, 48, 305, 135), style='marker')])
       for k, t in [('resources.assets:38', 'Work'), ('resources.assets:177', 'Items'),
                    ('resources.assets:185', 'Walk'), ('resources.assets:254', 'Bath'),
                    ('resources.assets:279', 'Sleep'), ('resources.assets:338', 'Shop')]},

    # ---- pink-glass 381x149 buttons: gj gothic, no outline -----------------
    **{k: dict(labels=[dict(en=t, rect=(82, 32, 300, 100), style='gothic')])
       for k, t in [('resources.assets:39', 'Variation'), ('resources.assets:49', 'Position'),
                    ('resources.assets:118', 'Outfit'), ('resources.assets:136', 'Undress')]},

    # ---- pink-glass buttons with white-outlined gothic glyphs -------------
    'resources.assets:153': dict(labels=[dict(en='Items', rect=(120, 28, 262, 108), style='gothic_w')]),
    'resources.assets:210': dict(labels=[dict(en='Stroke', rect=(160, 30, 300, 105), style='gothic_w')]),
    'resources.assets:225': dict(labels=[dict(en='Left Hand', rect=(160, 30, 300, 105), style='gothic_w')]),
    'resources.assets:281': dict(labels=[dict(en='Insert', rect=(160, 30, 300, 105), style='gothic_w')]),
    'resources.assets:335': dict(labels=[dict(en='Right Hand', rect=(160, 30, 300, 105), style='gothic_w')]),
    'resources.assets:328': dict(labels=[dict(en='Toys', rect=(117, 28, 262, 108), style='white_outline_gothic')]),
    'resources.assets:51':  dict(labels=[dict(en='Ejaculate', rect=(158, 15, 335, 122), style='white_outline_gothic')]),

    # ---- white marker text on pink / cards --------------------------------
    'resources.assets:57':  dict(labels=[dict(en='Back', rect=(110, 28, 272, 116), style='white_marker')]),
    # very thick white strokes (>51px) need a bigger background window
    'resources.assets:309': dict(labels=[dict(en='Unlock', rect=(122, 50, 418, 192), style='white_marker',
                                              med=101)]),
    'resources.assets:339': dict(labels=[dict(en='Cannot Unlock', rect=(45, 55, 500, 168), style='marker',
                                              color=[237, 187, 196], maxw=430),
                                         dict(en='Requirements not met', rect=(14, 178, 532, 250), style='marker',
                                              color=[237, 187, 196], maxw=500)]),
    'resources.assets:148': dict(labels=[dict(en='Counter', rect=(272, 12, 468, 72), style='white_marker',
                                              bg='solid')]),

    # ---- speed 1..5 (text-only sprites, 203x76: must fit inside) ----------
    **{k: dict(labels=[dict(en='Speed %s' % n, rect=(2, 2, 201, 74), style='marker_outline',
                            maxw=196, stroke_ratio=0.07, stroke_color=[255, 255, 255])])
       for k, n in [('resources.assets:181', 1), ('resources.assets:197', 2), ('resources.assets:192', 3),
                    ('resources.assets:164', 4), ('resources.assets:97', 5)]},

    # ---- two-line right / left aligned labels -----------------------------
    # text-only sprites: light glyph + darker outline
    'resources.assets:98': dict(labels=[dict(en='H Points:', rect=(85, 0, 437, 60), style='marker',
                                             align='bbox-right', color=[255, 255, 255],
                                             stroke_color=[152, 127, 147], stroke_ratio=0.075),
                                        dict(en='Total H Points:', rect=(85, 66, 437, 134), style='marker',
                                             align='bbox-right', color=[255, 255, 255],
                                             stroke_color=[152, 127, 147], stroke_ratio=0.075)]),
    'resources.assets:211': dict(labels=[dict(en='Ejaculations:', rect=(2, 0, 250, 58), style='marker',
                                              align='bbox-left', color=[92, 64, 63], maxw=240,
                                              stroke_color=[255, 255, 255], stroke_ratio=0.075),
                                         dict(en='Climaxes:', rect=(2, 68, 250, 130), style='marker',
                                              align='bbox-left', color=[92, 64, 63], maxw=240,
                                              stroke_color=[255, 255, 255], stroke_ratio=0.075)]),

    # ---- single line labels -----------------------------------------------
    'resources.assets:155': dict(labels=[dict(en='Ejaculations left today', rect=(2, 2, 381, 38), style='marker',
                                              align='bbox-center')]),
    'resources.assets:215': dict(labels=[dict(en='Task List', rect=(2, 2, 356, 74), style='marker',
                                              align='bbox-center')]),
    'resources.assets:234': dict(labels=[dict(en='Achievement\nUnlocked', rect=(18, 246, 334, 326),
                                              style='marker', maxw=300, spacing=0.05)]),
    'resources.assets:326': dict(labels=[dict(en='Event node', rect=(140, 10, 450, 85), style='marker',
                                              align='bbox-right'),
                                         dict(en='Unlock/Upgrade node', rect=(130, 120, 452, 205), style='marker',
                                              align='bbox-right')]),

    # ---- activity bars with LV (only the CJK part is replaced) ------------
    'resources.assets:66':  dict(labels=[dict(en='Activity', rect=(300, 20, 452, 105), style='marker',
                                              align='bbox-left', maxw=178)]),
    'resources.assets:144': dict(labels=[dict(en='Lewd', rect=(234, 20, 380, 105), style='marker',
                                              align='bbox-left')]),
    'resources.assets:200': dict(labels=[dict(en='Talk', rect=(236, 20, 382, 105), style='marker',
                                              align='bbox-left')]),
    'resources.assets:287': dict(labels=[dict(en='Model Making', rect=(158, 18, 462, 108), style='marker',
                                              align='bbox-left', maxw=312)]),
    'resources.assets:288': dict(labels=[dict(en='Stream', rect=(235, 20, 380, 105), style='marker',
                                              align='bbox-left')]),

    # ---- load / save ------------------------------------------------------
    'resources.assets:165': dict(labels=[dict(en='Load', rect=(96, 20, 244, 94), style='marker')]),
    'resources.assets:306': dict(labels=[dict(en='Save', rect=(96, 20, 244, 94), style='marker')]),

    # ---- status gauge backgrounds ----------------------------------------
    'resources.assets:92': dict(labels=[
        dict(en='Affection', rect=(950, 35, 1300, 112), style='marker', align='bbox-right', maxw=238, size=40),
        dict(en='Dependence', rect=(950, 125, 1300, 202), style='marker', align='bbox-right', maxw=238, size=40),
        dict(en='Followers', rect=(60, 222, 300, 286), style='marker', align='bbox-left'),
        dict(en='H Points', rect=(770, 222, 940, 286), style='marker', align='bbox-left'),
        dict(en='Money', rect=(60, 302, 270, 366), style='marker', align='bbox-left'),
        dict(en='Stamina', rect=(790, 302, 970, 366), style='marker', align='bbox-left', size=46)]),
    'resources.assets:201': dict(labels=[
        dict(en='Affection', rect=(950, 52, 1300, 130), style='marker', align='bbox-right', maxw=238, size=40),
        dict(en='Dependence', rect=(950, 165, 1300, 242), style='marker', align='bbox-right', maxw=238, size=40),
        dict(en='Followers', rect=(36, 280, 320, 356), style='marker', align='bbox-left'),
        dict(en='Money', rect=(595, 280, 810, 356), style='marker', align='bbox-left')]),

    # ---- big white marker pieces ------------------------------------------
    'resources.assets:295': dict(labels=[dict(en='Start Game', rect=(488, 248, 1222, 432), style='white_marker')]),
    'sharedassets0.assets:13': dict(labels=[dict(en='Reset Settings', rect=(190, 34, 592, 122), style='marker')]),
    'sharedassets0.assets:16': dict(labels=[dict(en='Back to Title', rect=(256, 34, 550, 122), style='marker')]),

    # ---- shop facades -----------------------------------------------------
    **{k: dict(labels=[dict(en='Adult Shop', rect=(45, 42, 460, 140), style='white_marker'),
                       dict(en='DVD  Books  Costumes  Toys', rect=(60, 208, 455, 258), style='marker')])
       for k in ['sharedassets0.assets:14', 'resources.assets:304']},
    'sharedassets0.assets:22': dict(labels=[dict(en='Electronics', rect=(100, 28, 402, 136), style='white_marker')]),
    'sharedassets0.assets:23': dict(labels=[dict(en='Pharmacy', rect=(55, 0, 440, 146), style='white_marker')]),
    'sharedassets0.assets:25': dict(labels=[dict(en='Supermarket', rect=(100, 18, 402, 152), style='white_marker')]),
    'sharedassets0.assets:38': dict(labels=[dict(en='Bookstore', rect=(140, 26, 362, 146), style='white_marker')]),

    # ---- settings panels --------------------------------------------------
    'sharedassets0.assets:29': dict(labels=[
        dict(en='Display Settings', rect=(340, 10, 672, 105), style='white_marker'),
        dict(en='Fullscreen', rect=(408, 235, 592, 330), style='marker'),
        dict(en='Resolution', rect=(95, 420, 332, 508), style='marker')]),
    'sharedassets0.assets:37': dict(labels=[
        dict(en='Text Settings', rect=(690, 15, 1022, 108), style='white_marker'),
        dict(en='Text Speed', rect=(95, 200, 570, 286), style='marker'),
        dict(en='Textbox Opacity', rect=(95, 370, 570, 456), style='marker')]),

    # ---- abas do menu 2048x1071: glifo branco dentro da aba rosa ----------
    # rect = interior da aba ativa (sem a moldura branca); maxw = largura util;
    # size fixo (+ cap) p/ as 4 abas sairem no MESMO tamanho visual;
    # grow/dev_lo maiores: o CJK tem sombra/glow e sobrava fantasma no fundo
    'resources.assets:149': dict(labels=[dict(en='Skill Tree', rect=(13, 17, 168, 55),
                                              style='white_marker', maxw=158, size=24, cap=True,
                                              grow=6, dev_lo=12)]),
    'resources.assets:117': dict(labels=[dict(en='Gallery', rect=(207, 17, 362, 55),
                                              style='white_marker', maxw=158, size=24, cap=True,
                                              grow=6, dev_lo=12)]),
    'resources.assets:248': dict(labels=[dict(en='Status', rect=(578, 17, 734, 55),
                                              style='white_marker', maxw=158, size=24, cap=True,
                                              grow=6, dev_lo=12)]),
    'resources.assets:72':  dict(labels=[dict(en='Achievements', rect=(390, 17, 545, 55),
                                              style='white_marker', maxw=158, size=24, cap=True,
                                              grow=6, dev_lo=12)]),

    # ---- paineis da tela de configuracao ----------------------------------
    # :18 = painel de volume (titulo branco na barra mauve + rotulo "主音量" escuro)
    'sharedassets0.assets:18': dict(labels=[
        dict(en='Volume Settings', rect=(670, 15, 1020, 101), style='white_marker',
             size=64, cap=True, maxw=520, grow=6, dev_lo=6,
             bg='rect', bg_rect=(60, 15, 1630, 100), bg_color=[207, 158, 157]),
        dict(en='Master', rect=(80, 215, 390, 320), style='marker',
             size=72, cap=True, maxw=330, grow=5, dev_lo=10)]),
    # :32 = painel de fundo das configuracoes (titulo branco "设置")
    'sharedassets0.assets:32': dict(labels=[
        dict(en='Settings', rect=(915, 20, 1145, 122), style='white_marker',
             size=64, cap=True, maxw=430, grow=13, dev_lo=4)]),
}
