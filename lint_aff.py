#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文語用に追加した affix 旗標の健全性チェック。

対象:
    WA  文語形容詞（ク/シク共用、head は連用形）
    WC  文語上二段（ヤ行 い、ワ行 ゐ）
    WD  文語下二段（ヤ行 え、ワ行 ゑ。ア行は WE）
    WE  文語ア行下二段（漢字語幹。0->る/れ/よ）
    W0  零 okurigana 漢字語幹の未定義マーカー（Zz と同様、aff で定義しない）

検査内容:
    - FLAG long と二文字旗標
    - 新旗標が SFX として一度だけ定義され、宣言数と規則数が一致
    - 規則に continuation class（affix/FLAGS）が無い
    - Zz が未定義のまま
    - WA の [^し]く / しく 条件と、く->し / く->0 の存在
    - 新旗標内の規則重複、想定外の stripping
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

NEW_FLAGS = ("WA", "WC", "WD", "WE")
FLAG_LEN = 2

# 各旗標で許可する stripping（命令形の 0 を含む）。
EXPECTED_STRIP = {
    "WA": {"く"},
    "WC": {"き", "ぎ", "し", "じ", "ち", "ぢ", "に", "び", "み", "り", "ひ", "い", "ゐ", "0"},
    "WD": {"け", "げ", "せ", "ぜ", "て", "で", "ね", "べ", "め", "れ", "へ", "ゑ", "え", "0"},
    "WE": {"0"},
}


@dataclass
class Rule:
    flag: str
    stripping: str
    affix: str
    condition: str
    line_no: int


@dataclass
class FlagDef:
    flag: str
    kind: str
    cross: str
    declared: int
    line_no: int
    rules: list[Rule] = field(default_factory=list)


def parse_aff(path: Path) -> tuple[dict[str, FlagDef], list[str]]:
    defs: dict[str, FlagDef] = {}
    errors: list[str] = []

    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if not parts:
            continue
        kind = parts[0]
        if kind not in ("SFX", "PFX"):
            continue
        if len(parts) < 4:
            errors.append(f"L{line_no}: {kind} 行字段不足: {line}")
            continue
        flag = parts[1]
        if flag in defs and defs[flag].line_no != line_no and len(parts) >= 4 and parts[2] in ("Y", "N"):
            errors.append(f"L{line_no}: 旗標 {flag} が重複定義されています")
            continue
        # ヘッダ: SFX flag Y|N count
        if parts[2] in ("Y", "N"):
            try:
                declared = int(parts[3])
            except ValueError:
                errors.append(f"L{line_no}: 規則数が整数ではありません: {line}")
                continue
            defs[flag] = FlagDef(flag, kind, parts[2], declared, line_no)
            continue
        # 規則: SFX flag stripping affix [condition] ...
        if flag not in defs:
            errors.append(f"L{line_no}: 旗標 {flag} のヘッダがありません")
            continue
        if len(parts) < 4:
            errors.append(f"L{line_no}: 規則のフィールドが不足しています: {line}")
            continue
        defs[flag].rules.append(Rule(flag, parts[2], parts[3], parts[4] if len(parts) > 4 else ".", line_no))
    return defs, errors


def check(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    defs, errors = parse_aff(path)

    if not re.search(r"(?m)^\s*FLAG\s+long\s*$", text):
        errors.append("FLAG long が宣言されていません")
    if re.search(r"(?m)^\s*(?:SFX|PFX)\s+Zz\s+", text):
        errors.append("Zz が affix 旗標として定義されています（未定義のままにする必要があります）")
    if re.search(r"(?m)^\s*(?:SFX|PFX)\s+W0\s+", text):
        errors.append("W0 が affix 旗標として定義されています（未定義のままにする必要があります）")

    for flag in NEW_FLAGS:
        d = defs.get(flag)
        if d is None:
            errors.append(f"{flag}: 定義がありません")
            continue
        if len(flag) != FLAG_LEN:
            errors.append(f"{flag}: FLAG long では二文字必要です")
        if d.kind != "SFX":
            errors.append(f"{flag}: SFX ではなく {d.kind} です")
        if len(d.rules) != d.declared:
            errors.append(f"{flag}: 宣言 {d.declared} 件 / 実際 {len(d.rules)} 件")
        if d.cross != "Y":
            errors.append(f"{flag}: 可組合せが Y ではありません（{d.cross}）")

        seen: Counter[tuple[str, str, str]] = Counter()
        for r in d.rules:
            if "/" in r.affix:
                errors.append(f"{flag} L{r.line_no}: continuation class 付き規則: {r.affix}")
            if r.stripping not in EXPECTED_STRIP[flag]:
                errors.append(f"{flag} L{r.line_no}: 想定外の stripping {r.stripping!r}")
            seen[(r.stripping, r.affix, r.condition)] += 1
        for key, n in seen.items():
            if n > 1:
                errors.append(f"{flag}: 同一規則が {n} 回あります: {key}")

    # WA の条件付き終止形規則を明示的に確認する。
    wa = defs.get("WA")
    if wa:
        pairs = {(r.affix, r.condition) for r in wa.rules}
        required = {("し", "[^し]く"), ("0", "しく")}
        for affix, cond in sorted(required - pairs):
            errors.append(f"WA: 必須規則がありません: affix={affix!r}, condition={cond!r}")
        for r in wa.rules:
            if r.stripping == "く" and r.affix in ("い", "しい"):
                errors.append(f"WA L{r.line_no}: 現代辞書形を派生する規則は禁止です: {r.affix}")

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="文語用 affix 旗標の lint")
    ap.add_argument("aff", nargs="?", default="../hunspell_ja_JP/ja_JP.aff",
                    help="aff ファイル（既定: ../hunspell_ja_JP/ja_JP.aff）")
    args = ap.parse_args()
    path = Path(args.aff)
    if not path.exists():
        print(f"[ERROR] ファイルがありません: {path}", file=sys.stderr)
        return 1

    errors = check(path)
    if errors:
        for e in errors:
            print(f"[NG] {e}", file=sys.stderr)
        print(f"\n{len(errors)} 件のエラー", file=sys.stderr)
        return 1

    defs, _ = parse_aff(path)
    print(f"[OK] {path}")
    for flag in NEW_FLAGS:
        d = defs[flag]
        print(f"  {flag}: {len(d.rules)} 規則（宣言 {d.declared}）")
    print("  Zz: 未定義")
    print("  W0: 未定義")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
