#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 bungo_master.csv 的 st: 目标审计成现代假名表记。

文語の head は歴史仮名の連用形でよいが、st: は現代辞典の見出しに合わせる。
ここでは歴史仮名の代表的な置換候補を作り、五部辞典の見出しに何本当たるかで
現代形を選ぶ。現代語の `おくふかい` のように、変換候補の方が当たらない語は
元のまま残す。

使い方:
    python3 modernize_st.py
    python3 modernize_st.py --out st_modern.tsv
"""

from __future__ import annotations

import argparse
import csv
import itertools
from pathlib import Path

from mdict_utils.reader import MDX

DEFAULT_DICTS = [
    ("大辞泉", "/home/yx/GoldenDict/日本語/大辞泉202610/DAIJISEN.J.mdx"),
    ("大辞林", "/home/yx/GoldenDict/日本語/（三省堂）スーパー大辞林［第四版］/daijirin2.mdx"),
    ("広辞苑7", "/home/yx/GoldenDict/日本語/（岩波）広辞苑［第七版］/（岩波）広辞苑［第七版］.mdx"),
    ("日国大2", "/home/yx/GoldenDict/日本語/（小学館）日本国語大辞典［第二版］/日本国語大辞典 第二版.mdx"),
    ("旺文社", "/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx"),
]

# 一文字でほぼ一意に現代仮名へ落とせるもの。
SIMPLE = str.maketrans({
    "ゐ": "い", "ゑ": "え", "を": "お",
    "ぢ": "じ", "づ": "ず",
})

# 語中だけ置換するハ行。語頭の ひ/ふ/へ/ほ/は は現代語にも多いので残す。
INNER = {
    "は": "わ", "ひ": "い", "ふ": "う", "へ": "え", "ほ": "お",
}


def variants(text: str, limit: int = 256) -> list[str]:
    """歴史仮名の現代仮名候補を作る。語頭のハ行は変換しない。"""
    options: list[list[str]] = []
    for i, ch in enumerate(text):
        opts = [ch]
        if ch in "ゐゑをぢづ":
            opts.append(ch.translate(SIMPLE))
        elif i > 0 and ch in INNER:
            opts.append(INNER[ch])
        options.append(opts)

    out: set[str] = set()
    for tup in itertools.product(*options):
        value = "".join(tup)
        if value != text:
            out.add(value)
        if len(out) >= limit:
            break
    return sorted(out)


def load_keys(paths: list[tuple[str, str]]) -> tuple[list[set[str]], list[str]]:
    keys: list[set[str]] = []
    names: list[str] = []
    for name, path in paths:
        if not Path(path).exists():
            continue
        dictionary = MDX(path)
        current = {
            key.decode("utf-8", "replace") if isinstance(key, bytes) else str(key)
            for key in dictionary.keys()
        }
        keys.append(current)
        names.append(name)
        print(f"[info] {name}: {len(current)} keys")
    return keys, names


def score(word: str, keys: list[set[str]]) -> int:
    return sum(word in current for current in keys)


def main() -> int:
    ap = argparse.ArgumentParser(description="st: 目标的历史假名→现代假名审计")
    ap.add_argument("--master", default="bungo_master.csv")
    ap.add_argument("--out", default="st_modern.tsv")
    ap.add_argument("--dict", action="append", default=[],
                    help="name=path 形式（複数可）。省略時は既定の五部")
    args = ap.parse_args()

    rows = list(csv.DictReader(Path(args.master).open(encoding="utf-8")))
    targets = sorted({
        target.strip()
        for row in rows
        for field in ("st_targets", "st_target_alt")
        for target in (row.get(field) or "").split(";")
        if target.strip()
    })

    if args.dict:
        paths = []
        for item in args.dict:
            name, _, path = item.partition("=")
            paths.append((name.strip(), path.strip()))
    else:
        paths = DEFAULT_DICTS
    keys, _names = load_keys(paths)

    # 既存の映射を保持する。final master に対して再実行しても、以前の
    # 変換が落ちて builder 側の st: が巻き戻らないようにする。
    mapping: dict[str, str] = {}
    hits: dict[tuple[str, str], tuple[str, str]] = {}
    out = Path(args.out)
    if out.exists():
        with out.open(encoding="utf-8", newline="") as fh:
            for item in csv.DictReader(fh, delimiter="\t"):
                old = (item.get("old") or "").strip()
                new = (item.get("new") or "").strip()
                if old and new:
                    mapping[old] = new
                    hits[(old, new)] = ((item.get("old_hits") or "").strip(),
                                        (item.get("new_hits") or "").strip())

    converted: list[tuple[str, str, int, int]] = []
    kept = 0
    unmatched = 0
    for target in targets:
        original_score = score(target, keys)
        candidates = [
            (score(candidate, keys), candidate)
            for candidate in variants(target)
        ]
        # 現代假名候補が一冊でも辞書見出しに存在するなら、現代假名表記を
        # 優先する。元の歴史假名の方が当たり本数が多い場合でも、表記の
        # 統一を優先する（例: あぢきなし -> あじきなし）。
        candidates = [item for item in candidates if item[0] > 0]
        if not candidates:
            kept += 1
            if original_score == 0:
                unmatched += 1
            continue
        # 当たり本数が同じなら、より短い候補を優先する。
        candidates.sort(key=lambda item: (item[0], -len(item[1]), item[1]), reverse=True)
        new_score, new = candidates[0]
        converted.append((target, new, original_score, new_score))
        mapping[target] = new
        hits[(target, new)] = (str(original_score), str(new_score))

    with out.open("w", encoding="utf-8", newline="") as fh:
        fh.write("old\tnew\told_hits\tnew_hits\n")
        for old, new in sorted(mapping.items()):
            old_hits, new_hits = hits.get((old, new), ("", ""))
            line = f"{old}\t{new}"
            if old_hits or new_hits:
                line += f"\t{old_hits}\t{new_hits}"
            fh.write(line + "\n")

    print(f"[info] targets={len(targets)} converted={len(converted)} kept={kept} "
          f"unmatched={unmatched} map={len(mapping)}")
    print(f"[info] {out}")
    for old, new, old_hits, new_hits in converted[:15]:
        print(f"  {old} -> {new} ({old_hits}->{new_hits})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
