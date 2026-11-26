#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 bungo_st.txt 追加/合并到 ja_JP.part.txt，输出 ja_JP.part_bungo.txt。

注意:
    同 head 不等于同词。part.txt 没有 reading/lemma 字段，无法可靠判断
    「熱く（動詞ほめく）」と「熱く（形容詞熱い連用形）」是否同词，因此
    这里只跳过完全相同的行，其余一律追加新行，由 add_homonym_flag.py 的
    Zz 负责保留同 head 多行。真正的按 lemma/reading 合并留给 master 层。
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="合并 bungo_st.txt 到 part.txt")
    ap.add_argument("--part", default="ja_JP.part.txt")
    ap.add_argument("--bungo", default="bungo_st.txt")
    ap.add_argument("--out", default="ja_JP.part_bungo.txt")
    args = ap.parse_args()

    part_lines = Path(args.part).read_text(encoding="utf-8").splitlines()
    bungo_lines = [l for l in Path(args.bungo).read_text(encoding="utf-8").splitlines() if l.strip()]

    existing = set(part_lines)
    appended = skipped = 0
    out = list(part_lines)
    for line in bungo_lines:
        if line in existing:
            skipped += 1
            continue
        out.append(line)
        existing.add(line)
        appended += 1

    Path(args.out).write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"[info] {args.out}: part {len(part_lines)} 行 + bungo 追加 {appended} 行"
          f"（同一行跳过 {skipped}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
