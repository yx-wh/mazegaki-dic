#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用五部电子辞典核对 bungo_master.csv 的 st: 目标是否存在。

MDX 是精确字符串匹配（NFC）。歴史的仮名遣いの見出しと現代仮名の st:
が一致しない場合もあるため、結果は合否判定ではなくカバレッジ行列として
出力する。canonical の並べ替えや人手レビューに使う。

用法:
    python3 validate_st_targets.py --master bungo_master.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path

try:
    from mdict_utils.reader import MDX
except ImportError:  # pragma: no cover
    MDX = None  # type: ignore

DEFAULT_DICTS = [
    ("旺文社古語辞典11", "/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx"),
    ("大修館新全訳古語辞典", "/home/yx/GoldenDict/日本語/大修館 新全訳古語辞典/ZYAKUKGN.mdx"),
    ("学研全訳古語辞典", "/home/yx/GoldenDict/日本語/（学研）全訳古語辞典/（学研）全訳古語辞典.mdx"),
    ("広辞苑7", "/home/yx/GoldenDict/日本語/（岩波）広辞苑［第七版］/（岩波）広辞苑［第七版］.mdx"),
    ("日本国語大辞典2", "/home/yx/GoldenDict/日本語/（小学館）日本国語大辞典［第二版］/日本国語大辞典 第二版.mdx"),
]

TAG_RE = re.compile(r"<[^>]+>", re.S)
HEADWORD_RE = re.compile(r"<headword[^>]*>(.*?)</headword>", re.S | re.I)
TITLE_RE = re.compile(r"<div[^>]*class=\"(?:title|midashi)[^\"]*\"[^>]*>(.*?)</div>", re.S | re.I)
ID_RE = re.compile(r"^(?:[A-Z]{2,}\d+|\d{6,})$")


def norm(text: str) -> set[str]:
    text = TAG_RE.sub("", text)
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u3000", " ").strip()
    out: set[str] = set()
    for part in re.split(r"[・\s]+", text):
        part = part.strip("【】[]()（）")
        if part:
            out.add(part)
    m = re.search(r"【(.*?)】", text)
    if m:
        for part in re.split(r"[・\s]+", m.group(1)):
            part = part.strip()
            if part:
                out.add(part)
    return out


def heads_from_value(html: str) -> set[str]:
    out: set[str] = set()
    for raw in HEADWORD_RE.findall(html):
        out |= norm(raw)
    for raw in TITLE_RE.findall(html):
        out |= norm(raw)
    return out


def collect_heads(path: Path) -> set[str]:
    heads: set[str] = set()
    for key, value in MDX(str(path)).items():
        k = key.decode("utf-8", "replace") if isinstance(key, bytes) else str(key)
        if not ID_RE.match(k):
            heads |= norm(k)
        html = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        if not html.startswith("@@@LINK="):
            heads |= heads_from_value(html)
    return heads


def read_targets(master: Path) -> list[str]:
    targets: set[str] = set()
    for row in csv.DictReader(master.open(encoding="utf-8")):
        for field in ("st_targets", "st_target_alt"):
            for t in re.split(r"[;；]", row.get(field) or ""):
                t = t.strip()
                if t:
                    targets.add(t)
    return sorted(targets)


def main() -> int:
    ap = argparse.ArgumentParser(description="核对 st: 目标的五部辞典覆盖")
    ap.add_argument("--master", default="bungo_master.csv")
    ap.add_argument("--cache", default="build/st_target_coverage.json")
    ap.add_argument("--out", default="build/st_target_coverage.tsv")
    ap.add_argument("--dict", action="append", default=[], help="name=path 形式（複数可）")
    args = ap.parse_args()

    if MDX is None:
        raise SystemExit("mdict-utils 未安装")

    dicts = DEFAULT_DICTS
    if args.dict:
        dicts = []
        for item in args.dict:
            name, _, path = item.partition("=")
            dicts.append((name.strip(), path.strip()))

    targets = read_targets(Path(args.master))
    target_set = set(targets)
    cache_path = Path(args.cache)
    cache: dict[str, list[str]] = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cache = {}

    hits: dict[str, set[str]] = {}
    for name, path in dicts:
        p = Path(path)
        if not p.exists():
            print(f"[warn] 辞典がありません: {name} {path}")
            continue
        if name in cache:
            hits[name] = set(cache[name]) & target_set
            print(f"[info] cache: {name} {len(hits[name])}/{len(targets)}")
            continue
        print(f"[info] scanning: {name} ...", flush=True)
        heads = collect_heads(p)
        found = target_set & heads
        hits[name] = found
        cache[name] = sorted(found)
        print(f"[info] {name}: {len(found)}/{len(targets)}")

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    names = [n for n, _ in dicts]
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter="\t")
        writer.writerow(["target", *names, "hit_count"])
        for t in targets:
            row = [t, *[("1" if t in hits.get(n, set()) else "0") for n in names]]
            writer.writerow([*row, sum(1 for n in names if t in hits.get(n, set()))])

    missing_all = [t for t in targets if not any(t in hits.get(n, set()) for n in names)]
    print(f"[info] 出力: {out}")
    print(f"[info] 全辞典で未ヒット: {len(missing_all)} / {len(targets)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
