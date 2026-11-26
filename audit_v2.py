#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审计 ja_JP.part.txt 中的 V2/v2 旗标。

V2/v2 在 ja_JP.aff 里没有定义，属于历史遗留的空旗标。它们并不都表示
文语二段动词：一部分只带 V2/v2，另一部分和现代五段/一段旗标混用。
本脚本只做分类与候选提示，不直接改 part.txt。

用法:
    python3 audit_v2.py [ja_JP.part.txt] [--aff ja_JP.aff] [--out build/v2_audit.tsv]
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path


def parse_defined_flags(aff_path: Path) -> set[str]:
    flags: set[str] = set()
    if not aff_path.exists():
        return flags
    for raw in aff_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 4 and parts[0] in ("SFX", "PFX") and parts[2] in ("Y", "N"):
            flags.add(parts[1])
    return flags


def split_flags(flags: str) -> list[str]:
    # FLAG long: 二文字区切り。空文字や奇数長はそのまま末尾に残す。
    return [flags[i:i + 2] for i in range(0, len(flags), 2)]


def candidate_class(head: str, flags: set[str]) -> tuple[str, str]:
    """返回 (candidate, reason)。candidate=review 表示需要人工核对。"""
    if flags - {"V2", "v2"}:
        return "review", "V2/v2 と他の旗標が混用"
    ending = head[-1:] if head else ""
    # V2 单独出现时，head 多是終止形。ハ行/ワ行下二段の終止形は ふ/う で
    # 終わりやすいが、上二段にも ふ/う 終止はあり得るため断定しない。
    if ending in ("ふ", "う"):
        return "下二段?", "V2 单独; 語尾が ふ/う。下二段の可能性が高いが要確認"
    return "review", "V2 单独; 終止形だけでは上二/下二を判定できない"


def audit(part_path: Path, aff_path: Path, out_path: Path) -> Counter:
    defined = parse_defined_flags(aff_path)
    stats: Counter = Counter()
    rows: list[dict[str, str]] = []

    with part_path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            headfield = line.split(" ", 1)[0]
            head, sep, flags = headfield.partition("/")
            if not sep:
                continue
            parts = split_flags(flags)
            if "V2" not in parts and "v2" not in parts:
                continue

            flags_set = set(parts)
            others = flags_set - {"V2", "v2"}
            defined_others = sorted(others & defined)
            undefined_others = sorted(others - defined)
            if not others:
                category = "only_v2"
            else:
                category = "mixed"
            cand, reason = candidate_class(head, flags_set)
            stats[category] += 1
            stats["total"] += 1

            rows.append({
                "line": str(line_no),
                "head": head,
                "flags": flags,
                "category": category,
                "other_flags": ",".join(sorted(others)),
                "defined_other_flags": ",".join(defined_others),
                "undefined_other_flags": ",".join(undefined_others),
                "ending": head[-1:] if head else "",
                "candidate": cand,
                "reason": reason,
            })

    rows.sort(key=lambda r: (r["category"], r["head"], int(r["line"])))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [
            "line", "head", "flags", "category", "other_flags",
            "defined_other_flags", "undefined_other_flags", "ending",
            "candidate", "reason",
        ], delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(description="审计 part.txt 中的 V2/v2")
    ap.add_argument("part", nargs="?", default="ja_JP.part.txt")
    ap.add_argument("--aff", default="/home/yx/git/hunspell_ja_JP/ja_JP.aff")
    ap.add_argument("--out", default="build/v2_audit.tsv")
    args = ap.parse_args()

    stats = audit(Path(args.part), Path(args.aff), Path(args.out))
    print(f"[info] 输出: {args.out}")
    print(f"[info] V2/v2 合計: {stats['total']} "
          f"(only_v2={stats['only_v2']}, mixed={stats['mixed']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
