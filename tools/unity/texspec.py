"""Target spec: resolved against tex_all.json for sizes. Keeps translations in one place."""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ALL = {('%s:%d' % (t['file'], t['path_id'])): t for t in json.load(open(os.path.join(HERE, 'tex_all.json')))}

# key -> (cur, en, style, [label dicts])  ; style: marker | gothic | gothic_w (white outline)
TARGETS = {
    'resources.assets:33':  ('是', 'Yes', 'marker'),
    'resources.assets:292': ('否', 'No', 'marker'),
    'resources.assets:38':  ('工作', 'Work', 'marker'),
    'resources.assets:177': ('道具', 'Items', 'marker'),
    'resources.assets:185': ('散步', 'Walk', 'marker'),
    'resources.assets:254': ('洗澡', 'Bath', 'marker'),
    'resources.assets:279': ('睡觉', 'Sleep', 'marker'),
    'resources.assets:338': ('购物', 'Shop', 'marker'),
    'resources.assets:39':  ('差分变更', 'Variation', 'gothic'),
    'resources.assets:49':  ('体位变更', 'Position', 'gothic'),
    'resources.assets:118': ('服装变更', 'Outfit', 'gothic'),
    'resources.assets:136': ('服装状态', 'Undress', 'gothic'),
    'resources.assets:153': ('道具', 'Items', 'gothic_w'),
    'resources.assets:210': ('活塞', 'Stroke', 'gothic_w'),
    'resources.assets:225': ('左手', 'Left Hand', 'gothic_w'),
    'resources.assets:281': ('插入', 'Insert', 'gothic_w'),
    'resources.assets:328': ('玩具', 'Toys', 'gothic_w'),
    'resources.assets:335': ('右手', 'Right Hand', 'gothic_w'),
    'resources.assets:57':  ('返回', 'Back', 'marker'),
    'resources.assets:51':  ('射精', 'Ejaculate', 'gothic_w'),
    'resources.assets:181': ('速度1', 'Speed 1', 'gothic'),
    'resources.assets:197': ('速度2', 'Speed 2', 'gothic'),
    'resources.assets:192': ('速度3', 'Speed 3', 'gothic'),
    'resources.assets:164': ('速度4', 'Speed 4', 'gothic'),
    'resources.assets:97':  ('速度5', 'Speed 5', 'gothic'),
    'resources.assets:98':  ('H点数/累计H点数', 'H Points:/Total H Points:', 'marker'),
    'resources.assets:211': ('射精次数/高潮次数', 'Ejaculations:/Climaxes:', 'marker'),
    'resources.assets:155': ('本日剩余射精回数', 'Ejaculations left today', 'marker'),
    'resources.assets:148': ('计数器', 'Counter', 'marker'),
    'resources.assets:215': ('任务列表', 'Task List', 'marker_faint'),
    'resources.assets:234': ('成就解锁', 'Achievement Unlocked', 'marker'),
    'resources.assets:309': ('解锁', 'Unlock', 'marker'),
    'resources.assets:339': ('无法解锁/条件未达成', 'Cannot Unlock/Requirements not met', 'marker'),
    'resources.assets:326': ('事件节点/解锁·强化节点', 'Event node/Unlock/Upgrade node', 'marker'),
    'resources.assets:66':  ('SNS活动 LV', 'SNS Activity LV', 'marker'),
    'resources.assets:144': ('色色 LV', 'Lewd LV', 'marker'),
    'resources.assets:200': ('对话 LV', 'Talk LV', 'marker'),
    'resources.assets:287': ('皮套制作 LV', 'Model Making LV', 'marker'),
    'resources.assets:288': ('直播 LV', 'Stream LV', 'marker'),
    'resources.assets:165': ('读取', 'Load', 'marker'),
    'resources.assets:306': ('保存', 'Save', 'marker'),
    'resources.assets:92':  ('好感度/依赖度/订阅人数/持有金/H点数/体力',
                             'Affection/Dependence/Followers/Money/H Points/Stamina', 'marker'),
    'resources.assets:201': ('好感度/依赖度/订阅人数/持有金',
                             'Affection/Dependence/Followers/Money', 'marker'),
    'resources.assets:295': ('开始游戏', 'Start Game', 'marker'),
    'sharedassets0.assets:13': ('设置初始化', 'Reset Settings', 'marker'),
    'sharedassets0.assets:16': ('回到标题', 'Back to Title', 'marker'),
    'sharedassets0.assets:14': ('成人用品店/DVD书情趣服装玩具',
                                'Adult Shop/DVD Books Costumes Toys', 'marker'),
    'resources.assets:304': ('成人用品店/DVD书情趣服装玩具',
                             'Adult Shop/DVD Books Costumes Toys', 'marker'),
    'sharedassets0.assets:22': ('电器店', 'Electronics', 'marker'),
    'sharedassets0.assets:23': ('药店', 'Pharmacy', 'marker'),
    'sharedassets0.assets:25': ('超市', 'Supermarket', 'marker'),
    'sharedassets0.assets:38': ('书店', 'Bookstore', 'marker'),
    'sharedassets0.assets:29': ('画面设置/全屏/分辨率', 'Display Settings/Fullscreen/Resolution', 'marker'),
    'sharedassets0.assets:37': ('文本设置/文字显示速度/对话框透明度',
                                'Text Settings/Text Speed/Textbox Opacity', 'marker'),

    # ---- abas do menu (2048x1071: o rotulo fica assado na ABA ATIVA) ------
    'resources.assets:149': ('技能树', 'Skill Tree', 'white_marker'),
    'resources.assets:117': ('CG鉴赏', 'Gallery', 'white_marker'),
    'resources.assets:248': ('属性面板', 'Status', 'white_marker'),
    'resources.assets:72':  ('実績解放', 'Achievements', 'white_marker'),

    # ---- paineis da tela de configuracao ----------------------------------
    'sharedassets0.assets:18': ('音量设置/主音量', 'Volume Settings/Master', 'white_marker'),
    'sharedassets0.assets:32': ('设置', 'Settings', 'white_marker'),
}


def resolved():
    out = []
    for key, (cur, en, style) in TARGETS.items():
        t = ALL.get(key)
        if not t:
            raise KeyError(key)
        out.append(dict(key=key, file=t['file'], path_id=t['path_id'], name=t['name'],
                        w=t['w'], h=t['h'], stream=t['stream'], cur=cur, en=en, style=style))
    return out


if __name__ == '__main__':
    r = resolved()
    print(len(r), 'targets')
    for t in r:
        print('%-24s %-22s %-34s %sx%s stream=%r' % (t['key'], t['name'], t['en'], t['w'], t['h'], t['stream']))
