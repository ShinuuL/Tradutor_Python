"""Triagem das 366 texturas: separa nomes 'de UI' (rotulo curto) de ilustracao/personagem."""
import json, os, re

WT = r"C:\Users\kinga\AppData\Local\Temp\opencode\gtrans"
all_tex = json.load(open(os.path.join(WT, "tex_all.json"), encoding="utf-8"))
inv = {e["key"] for e in json.load(open(os.path.join(WT, "tex_inventory.json"), encoding="utf-8"))}
tabs = {"resources.assets:149", "resources.assets:117", "resources.assets:248", "resources.assets:72"}

ILUST = re.compile(r"(立ち絵|イラスト|背景|表情|差分|衣装|ポーズ|目|口|眉|腕|手|脚|体|髪|顔|"
                   r"icon|Icon|ICON|logo|Logo|LOGO|bg|Bg|BG|_cg|CG|title|Title|sprite|Sprite|"
                   r"front|back|side|normal|smile|angry|sad|happy|blush|half|close|open)")
UIHINT = re.compile(r"(按钮|画面|一覧|パネル|パネル|枠|フレーム|設定|解除|解放|不可|完了|開始|"
                    r"标题|タイトル|メニュー|説明|テキスト|テキスト|文字|数値|ゲージ|バー|"
                    r"ログ|通知|ポップ|ダイアログ|確認|警告|エラー|画像|表示|選択|決定|キャンセル|"
                    r"戻る|次へ|前へ|閉じる|はい|いいえ|保存|読込|ロード|セーブ)")

ui, resto = [], []
for t in all_tex:
    key = "%s:%d" % (t["file"], t["path_id"])
    t = dict(t, key=key, inv=key in inv or key in tabs)
    nm = t["name"]
    curto = len(nm) <= 10 and not ILUST.search(nm)
    if UIHINT.search(nm) or curto:
        ui.append(t)
    else:
        resto.append(t)

print("total=%d  ui/curto=%d  resto(ilustracao)=%d" % (len(all_tex), len(ui), len(resto)))
print()
print("=== UI/curto (ainda NAO inventariadas: %d) ===" % sum(1 for t in ui if not t["inv"]))
for t in sorted(ui, key=lambda x: (x["inv"], x["name"])):
    print("  %s %-6s %5dx%-5d %s%s" % ("[x]" if t["inv"] else "[ ]", t["key"], t["w"], t["h"],
                                      t["name"], "  STREAM" if t["stream"] else ""))
print()
print("=== resto (amostra de nomes, 40) ===")
for t in resto[:40]:
    print("  %s %-6s %5dx%-5d %s" % ("[x]" if t["inv"] else "[ ]", t["key"], t["w"], t["h"], t["name"]))
json.dump({"ui": ui, "resto": resto}, open(os.path.join(WT, "texstage", "triagem.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
