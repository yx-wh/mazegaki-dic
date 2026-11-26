#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成文語词条源数据 bungo_master.csv。

数据来源:
    - 旺文社古語辞典 MDX 的見出し・品詞・活用表（歴史的仮名遣い）
    - ja_JP.part.txt 中已有的 XA/xA 形容詞条目（补充/校验）
    - build/v2_audit.tsv 中仅 V2/v2 的条目（只进人工复核队列）

首期只输出:
    WA  文語形容詞（ク/シク共用）
    WC  文語上二段
    WD  文語下二段（非ア/ヤ行）
    WE  文語ア行下二段（漢字語幹、得 など）
    WF  文語ヤ行下二段

用法:
    python3 build_bungo_master.py \
        --part ja_JP.part.txt \
        --mdict '/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx' \
        --out bungo_master.csv \
        --review build/bungo_review.tsv
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import historical_kana as hk

try:
    from mdict_utils.reader import MDX
except ImportError:  # pragma: no cover
    MDX = None  # type: ignore

POS_RE = re.compile(r"<pos[^>]*>(.*?)</pos>", re.S | re.I)
HEADWORD_RE = re.compile(r"<headword[^>]*class=\"([^\"]*)\"[^>]*>(.*?)</headword>", re.S | re.I)
TABLE_RE = re.compile(r"<table[^>]*class=\"[^\"]*popup[^\"]*\".*?</table>", re.S | re.I)
CELL_RE = re.compile(r"<t([hd])[^>]*>(.*?)</t\1>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>", re.S)
ST_RE = re.compile(r"st:(\S+)")

WD_STRIP = set("けげせぜてでねべめれへゑ")
WC_STRIP = set("きぎしじちぢにびみりひい")


def parse_part(part_path: Path) -> tuple[set[str], dict[str, list[str]]]:
    normal: set[str] = set()
    morph: dict[str, list[str]] = defaultdict(list)
    with part_path.open(encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            headfield, _, rest = line.partition(" ")
            head, sep, _flags = headfield.partition("/")
            if not sep or not head:
                continue
            targets = ST_RE.findall(rest)
            if targets:
                morph[head].extend(targets)
            else:
                normal.add(head)
    return normal, morph


def resolve_normal(head: str, normal: set[str], morph: dict[str, list[str]],
                   seen: set[str] | None = None) -> str | None:
    if head in normal:
        return head
    if seen is None:
        seen = set()
    if head in seen:
        return None
    seen.add(head)
    for target in morph.get(head, ()):
        got = resolve_normal(target, normal, morph, seen)
        if got:
            return got
    return None


def choose_target(candidates: Iterable[str], normal: set[str],
                  morph: dict[str, list[str]]) -> str | None:
    for cand in candidates:
        got = resolve_normal(cand, normal, morph)
        if got:
            return got
    return None


def extract_headwords(html: str) -> tuple[str, str]:
    kana = kanji = ""
    for cls, raw in HEADWORD_RE.findall(html):
        if "かな" in cls and "現代かな" not in cls and not kana:
            kana = hk.clean_kana_head(raw)
        elif "表記" in cls and not kanji:
            kanji = hk.clean_kanji_head(raw)
    return kana, kanji


def extract_renyou(html: str) -> str | None:
    table = TABLE_RE.search(html)
    if not table:
        return None
    cells = CELL_RE.findall(table.group(0))
    if len(cells) < 14:
        return None
    texts = [TAG_RE.sub("", raw).strip() for _tag, raw in cells]
    try:
        idx = texts.index("連用")
    except ValueError:
        return None
    # 1 行目が 7 列（型 + 未然..命令）、2 行目が 7 列（活用 + 各形）。
    if idx + 7 >= len(cells):
        return None
    return hk.first_alt(cells[idx + 7][1])


def classify_pos(pos: str) -> tuple[str, str] | None:
    """返回 (pos_class, row) 或 None。

    pos_class: 形容詞 / 上二 / 下二
    row: ク / シク / ア / カ / サ / タ / ナ / ハ / マ / ヤ / ラ / ワ / ガ / ザ / ダ / バ

    助動詞（助動ラ下二型）や接尾辞（接尾バ上二型）は独立語ではないので除外する。
    """
    if pos.startswith("形ク"):
        return "形容詞", "ク"
    if pos.startswith("形シク"):
        return "形容詞", "シク"
    m = re.match(r"^[自他]([^\s]+?)(上二|下二)", pos)
    if m:
        return m.group(2), m.group(1)
    return None


def make_renyou(terminal: str, renyou_cell: str) -> str:
    if hk.ends_with_kana(terminal):
        return terminal[:-1] + renyou_cell
    return terminal


def build_rows(mdict_path: Path, normal: set[str], morph: dict[str, list[str]],
               review: list[dict[str, str]]) -> list[dict[str, str]]:
    if MDX is None:
        raise SystemExit("mdict-utils 未安装：pip3 install mdict-utils --break-system-packages")
    if not mdict_path.exists():
        raise SystemExit(f"MDX がありません: {mdict_path}")

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(head: str, reading: str, lemma: str, pos: str, conj: str,
            flags: str, source: str, note: str) -> None:
        if not head or not flags:
            return
        key = (head, flags)
        if key in seen:
            return
        seen.add(key)
        rows.append({
            "head": head,
            "reading": reading,
            "lemma": lemma,
            "pos": pos,
            "conjugation": conj,
            "st_targets": lemma,
            "flags": flags,
            "source": source,
            "note": note,
        })

    for key, value in MDX(str(mdict_path)).items():
        html = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        if html.startswith("@@@LINK="):
            continue
        pm = POS_RE.search(html)
        if not pm:
            continue
        pos_text = TAG_RE.sub("", pm.group(1)).strip()
        cls = classify_pos(pos_text)
        if not cls:
            continue
        pos_class, row = cls
        kana_term, kanji_term = extract_headwords(html)
        if not kana_term:
            continue
        renyou_cell = extract_renyou(html)
        if not renyou_cell:
            review.append({
                "head": kanji_term or kana_term,
                "flags": "",
                "reason": f"活用表が取れない (pos={pos_text})",
                "source": f"旺文社:{kana_term}",
            })
            continue
        kana_renyou = make_renyou(kana_term, renyou_cell)
        kanji_renyou = make_renyou(kanji_term, renyou_cell) if kanji_term else ""

        if pos_class == "形容詞":
            conj = row
            flags = "WA"
            mod_k = choose_target(hk.modern_adjective_candidates(kanji_term, conj), normal, morph)
            mod_j = choose_target(hk.modern_adjective_candidates(kana_term, conj), normal, morph)
            lemma_k = mod_k or mod_j or kanji_term or kana_term
            lemma_j = mod_j or mod_k or kana_term or kanji_term
            if kanji_renyou:
                add(kanji_renyou, kana_renyou, lemma_k, "形容詞", conj,
                    flags, f"旺文社:{kana_term}", f"pos={pos_text}")
            add(kana_renyou, kana_renyou, lemma_j, "形容詞", conj,
                flags, f"旺文社:{kana_term}", f"pos={pos_text}")
            continue

        conj = pos_class
        if pos_class == "上二":
            if not kana_renyou or kana_renyou[-1] not in WC_STRIP:
                review.append({"head": kanji_term or kana_term, "flags": "WC",
                               "reason": f"上二段の連用形末尾が想定外: {kana_renyou}", "source": f"旺文社:{kana_term}"})
                continue
            flags = "WC"
        else:  # 下二
            if row == "ア":
                # kana head「え」は FULLSTRIP が必要になるため使わない。
                # 漢字語幹（得）にだけ 0->る/れ/よ を当てる。
                if not kanji_renyou or not kanji_term or hk.ends_with_kana(kanji_term):
                    review.append({"head": kanji_term or kana_term, "flags": "WE",
                                   "reason": "ア行下二段で漢字語幹の連用形を特定できない",
                                   "source": f"旺文社:{kana_term}"})
                    continue
                flags = "WE"
                mod_k = choose_target(hk.modern_verb_candidates(kanji_term, conj), normal, morph)
                mod_j = choose_target(hk.modern_verb_candidates(kana_term, conj), normal, morph)
                lemma = mod_k or mod_j or kanji_term
                add(kanji_renyou, kana_renyou, lemma, "動詞", conj,
                    flags, f"旺文社:{kana_term}", f"pos={pos_text}; kana head skipped")
                continue
            if row == "ヤ":
                flags = "WF"
            else:
                if not kana_renyou or kana_renyou[-1] not in WD_STRIP:
                    review.append({"head": kanji_term or kana_term, "flags": "WD",
                                   "reason": f"下二段の連用形末尾が想定外: {kana_renyou}", "source": f"旺文社:{kana_term}"})
                    continue
                flags = "WD"

        # 漢字語幹が「寝」のように仮名語尾を持たない場合、WD/WC の
        # 接尾辞規則は適用できない（kana head も一文字で FULLSTRIP が必要）。
        # 得 は WE の 0->る/れ/よ で別扱い済み。
        if kanji_renyou and flags in ("WC", "WD", "WF") and not hk.ends_with_kana(kanji_renyou):
            review.append({"head": kanji_term or kana_term, "flags": flags,
                           "reason": f"漢字語幹に仮名語尾がない: {kanji_renyou}",
                           "source": f"旺文社:{kana_term}"})
            continue

        mod_k = choose_target(hk.modern_verb_candidates(kanji_term, conj), normal, morph)
        mod_j = choose_target(hk.modern_verb_candidates(kana_term, conj), normal, morph)
        lemma_k = mod_k or mod_j or kanji_term or kana_term
        lemma_j = mod_j or mod_k or kana_term or kanji_term
        if kanji_renyou:
            add(kanji_renyou, kana_renyou, lemma_k, "動詞", conj,
                flags, f"旺文社:{kana_term}", f"pos={pos_text}")
        add(kana_renyou, kana_renyou, lemma_j, "動詞", conj,
            flags, f"旺文社:{kana_term}", f"pos={pos_text}")

    return rows


def augment_from_part(part_path: Path, rows: list[dict[str, str]],
                      normal: set[str], morph: dict[str, list[str]]) -> None:
    """补上 part.txt 中 XA/xA 的形容詞，防止 MDX 漏收。"""
    seen = {(r["head"], r["flags"]) for r in rows}
    with part_path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, 1):
            line = raw.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            headfield = line.split(" ", 1)[0]
            head, sep, flags = headfield.partition("/")
            if not sep or not head.endswith("し"):
                continue
            pairs = {flags[i:i + 2] for i in range(0, len(flags) - 1, 2)}
            if "XA" in pairs:
                conj = "ク"
            elif "xA" in pairs:
                conj = "シク"
            else:
                continue
            renyou = head[:-1] + ("く" if conj == "ク" else "しく")
            target = choose_target(hk.modern_adjective_candidates(head, conj), normal, morph)
            if not target:
                continue
            key = (renyou, "WA")
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "head": renyou,
                "reading": renyou if not re.search(r"[一-龯]", renyou) else "",
                "lemma": target,
                "pos": "形容詞",
                "conjugation": conj,
                "st_targets": target,
                "flags": "WA",
                "source": f"part.txt:{line_no}",
                "note": "part.txt XA/xA supplement",
            })


def collect_review_from_v2(review_path: Path, review: list[dict[str, str]]) -> None:
    if not review_path.exists():
        return
    with review_path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            if row.get("category") != "only_v2":
                continue
            review.append({
                "head": row.get("head", ""),
                "flags": row.get("flags", ""),
                "reason": row.get("reason", "") or "V2 单独，需要人工判定上二/下二",
                "source": f"v2_audit line {row.get('line', '')}",
            })


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 bungo_master.csv")
    ap.add_argument("--part", default="ja_JP.part.txt")
    ap.add_argument("--mdict", default="/home/yx/GoldenDict/日本語/旺文社古語辞典 第十一版/旺文社古語辞典 第十一版.mdx")
    ap.add_argument("--out", default="bungo_master.csv")
    ap.add_argument("--review", default="build/bungo_review.tsv")
    ap.add_argument("--v2-audit", default="build/v2_audit.tsv")
    args = ap.parse_args()

    part_path = Path(args.part)
    normal, morph = parse_part(part_path)
    review: list[dict[str, str]] = []
    rows = build_rows(Path(args.mdict), normal, morph, review)
    augment_from_part(part_path, rows, normal, morph)
    collect_review_from_v2(Path(args.v2_audit), review)

    rows.sort(key=lambda r: (r["flags"], r["head"]))
    out = Path(args.out)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "head", "reading", "lemma", "pos", "conjugation",
            "st_targets", "flags", "source", "note",
        ])
        writer.writeheader()
        writer.writerows(rows)

    rev = Path(args.review)
    rev.parent.mkdir(parents=True, exist_ok=True)
    with rev.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["head", "flags", "reason", "source"], delimiter="\t")
        writer.writeheader()
        writer.writerows(review)

    from collections import Counter
    counts = Counter(r["flags"] for r in rows)
    print(f"[info] master: {out} ({len(rows)} 行) {dict(sorted(counts.items()))}")
    print(f"[info] review: {rev} ({len(review)} 行)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
