import os, re, sys
import UnityPy

GAME = r"D:\Segredo\[Ryuugames] RY-RJ01725309 (1)\ぱんきじしぇいく ゲーム総集編\10.突然同居した従姉妹はVTuberになるらしい-俺だけが知る秘密の素顔-"
dll = os.path.join(GAME, "V_ikusei_Data", "Managed", "Assembly-CSharp.dll")
raw = open(dll, "rb").read()

# UTF-8 and UTF-16LE string literals
u8 = re.findall(rb"[\x20-\x7e\xc2-\xf4][\x20-\x7e\x80-\xbf]{3,}", raw)
strings = set()
for m in re.finditer(rb"[\x20-\x7e]{4,}", raw):
    strings.add(m.group().decode("ascii"))
# utf16
for m in re.finditer(rb"(?:[\x20-\x7e]\x00){4,}", raw):
    strings.add(m.group().decode("utf-16-le"))

keys = [s for s in strings if re.search(r"(?i)resources|\.csv|scenario|lineId|message|load|TextAsset|excel|xlsx|sheet|table|dialog|subtitle|local|lang", s)]
for s in sorted(keys):
    print(s)
print("---total---", len(strings))
