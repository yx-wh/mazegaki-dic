#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成文語词条源数据 bungo_master.csv。

数据来源:
    - 旺文社古語辞典 MDX 的見出し・品詞・活用表（歴史的仮名遣い）
    - ja_JP.part.txt 中已有的 XA/xA 形容詞条目（补充/校验）
    - build/v2_audit.tsv 中仅 V2/v2 的条目（未被 master 覆盖时进人工复核）

旺文社は一つの見出しに複数の活用表を持つことがある（例: おそる は
ラ四・ラ上二・ラ下二）。ここでは <pos> ではなく各 popup 表の表頭を
正とし、表ごとに 1 行を生成する。

首期只输出:
    WA  文語形容詞（ク/シク共用）
    WC  文語上二段（ヤ行 い、ワ行 ゐ）
    WD  文語下二段（ヤ行 え、ワ行 ゑ を含む。ア行は WE）
    WE  文語ア行下二段（漢字語幹、得 など）
    W0  零 okurigana 漢字語幹（消/寝/隠寝/来経/言出 など、規則なし）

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
import unicodedata
from collections import Counter, defaultdict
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

WD_STRIP = set("けげせぜてでねべめれへゑえ")
WC_STRIP = set("きぎしじちぢにびみりひいゐ")

# 零 okurigana 語幹でも、現代語形が別語になるものは古典形を st にする。
# 言出（ことづ）の現代「言い出す」は 言ひ出づ 由来で、別語。
CLASSICAL_ONLY_ZERO = {"言出"}

# 現代語形が自動候補に出ないが、実在する零 okurigana 語幹の補完。
MANUAL_MODERN_ZERO = {"消": "消える"}

# 文語形から規則的に現代形を作れない語の補完（kana terminal -> modern）。
MANUAL_MODERN_BY_KANA: dict[str, str] = {}

# 文語形の辞書形が規則的な modern_*_candidates に出ない語。
# st: は「意味的な現代語」ではなく、辞典の見出しに合わせる。
# あがまえる は日国大の他ハ下一で、〓あがまふ〔他ハ下二〕。
MANUAL_BOTH_BY_KANA = {"あがまふ": ("あがまう", "あがまえる")}

# table-less / V2 監査で個別に確定した行。
MANUAL_ROWS = [
    {
        "head": "あきさび",
        "reading": "あきさび",
        "lemma": "あきさぶ",
        "pos": "動詞",
        "conjugation": "上二",
        "st_targets": "あきさぶ",
        "st_policy": "classical",
        "st_target_alt": "",
        "flags": "WC",
        "source": "v2_audit:2661",
        "note": "あきさぶ バ行上二段; 大辞泉/大辞林/広辞苑",
    },
]

# V2 終止形 -> 実際の連用形（規則的な _TO_I/_TO_E で届かないもの）。
V2_RENYOU_OVERRIDES = {"あがまう": "あがまへ", "あきさぶ": "あきさび"}

# 終止形末字 -> 上二段/下二段の連用形末字（V2 の review 去重用）
_TO_I = dict(zip("うくぐすずつづぬふぶむゆる", "いきぎしじちぢにひびみいり"))
_TO_E = dict(zip("うくぐすずつづぬふぶむゆる", "えけげせぜてでねへべめえれ"))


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


def choose_modern_target(candidates: Iterable[str], normal: set[str],
                         morph: dict[str, list[str]], terminal: str) -> str | None:
    """候補が文語 terminal 自身に落ちた場合は「現代形なし」として扱う。"""
    got = choose_target(candidates, normal, morph)
    return got if got and got != terminal else None


def extract_headwords(html: str) -> tuple[str, str]:
    kana = kanji = ""
    for cls, raw in HEADWORD_RE.findall(html):
        if "かな" in cls and "現代かな" not in cls and not kana:
            kana = hk.clean_kana_head(raw)
        elif "表記" in cls and not kanji:
            kanji = hk.clean_kanji_head(raw)
    return kana, kanji


def extract_pos_texts(html: str) -> list[str]:
    out: list[str] = []
    for raw in POS_RE.findall(html):
        text = TAG_RE.sub("", raw).strip()
        if text:
            out.append(text)
    return out


def extract_tables(html: str) -> list[tuple[str, str]]:
    """返回 [(表頭の活用型, 連用形セル), ...]。

    表頭の 1 セル目が `形ク` / `ラ上二` / `ラ下二` など。`おそる` のように
    同じ見出しに複数の表がある場合は、すべて返す。
    """
    out: list[tuple[str, str]] = []
    for match in TABLE_RE.finditer(html):
        cells = CELL_RE.findall(match.group(0))
        if len(cells) < 14:
            continue
        texts = [TAG_RE.sub("", raw).strip() for _tag, raw in cells]
        label = texts[0]
        try:
            idx = texts.index("連用")
        except ValueError:
            continue
        if idx + 7 >= len(cells):
            continue
        out.append((label, hk.first_alt(cells[idx + 7][1])))
    return out


def classify_table(label: str) -> tuple[str, str] | None:
    """表頭から (pos_class, row) を返す。

    pos_class: 形容詞 / 上二 / 下二
    row: ク / シク / ア / カ / サ / タ / ナ / ハ / マ / ヤ / ラ / ワ / ガ / ザ / ダ / バ
    """
    if label.startswith("形ク"):
        return "形容詞", "ク"
    if label.startswith("形シク"):
        return "形容詞", "シク"
    m = re.match(r"^(.*?)(上二|下二)$", label)
    if m and m.group(1):
        return m.group(2), m.group(1)[-1]
    return None


def make_renyou(terminal: str, renyou_cell: str) -> str:
    if hk.ends_with_kana(terminal):
        return terminal[:-1] + renyou_cell
    return terminal


def norm_word(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return (text.replace("を", "お").replace("ゐ", "い").replace("ゑ", "え")
                .replace("ヰ", "イ").replace("ヱ", "エ")
                .replace("ぢ", "じ").replace("づ", "ず")
                .replace("ヂ", "ジ").replace("ヅ", "ズ"))


def renyou_candidates(terminal: str) -> list[str]:
    """V2 の終止形から上二/下二の連用形候補を作る（review 去重用）。"""
    if not hk.ends_with_kana(terminal):
        return []
    base, last = terminal[:-1], terminal[-1]
    out: list[str] = []
    if last in _TO_I:
        out.append(base + _TO_I[last])
    if last in _TO_E:
        out.append(base + _TO_E[last])
    return out


def build_covered(rows: list[dict[str, str]]) -> set[str]:
    covered: set[str] = set()
    for row in rows:
        for key in ("head", "reading", "lemma"):
            value = (row.get(key) or "").strip()
            if value:
                covered.add(norm_word(value))
    return covered


def build_rows(mdict_path: Path, normal: set[str], morph: dict[str, list[str]],
               review: list[dict[str, str]]) -> list[dict[str, str]]:
    if MDX is None:
        raise SystemExit("mdict-utils 未安装：pip3 install mdict-utils --break-system-packages")
    if not mdict_path.exists():
        raise SystemExit(f"MDX がありません: {mdict_path}")

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(head: str, reading: str, lemma: str, pos: str, conj: str,
            flags: str, source: str, note: str,
            st_policy: str = "modern", st_target_alt: str = "") -> None:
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
            "st_policy": st_policy,
            "st_target_alt": st_target_alt,
            "flags": flags,
            "source": source,
            "note": note,
        })

    def review_add(head: str, flags: str, reason: str, source: str) -> None:
        review.append({"head": head, "flags": flags, "reason": reason, "source": source})

    for _key, value in MDX(str(mdict_path)).items():
        html = value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)
        if html.startswith("@@@LINK="):
            continue
        pos_texts = extract_pos_texts(html)
        if not any(("形ク" in p or "形シク" in p or "上二" in p or "下二" in p)
                   for p in pos_texts):
            continue
        # 助動詞・接尾辞だけの項目は独立語ではないので対象外。
        if pos_texts and all(("助動" in p or "接尾" in p) for p in pos_texts):
            continue
        kana_term, kanji_term = extract_headwords(html)
        if not kana_term:
            continue
        tables = extract_tables(html)
        if not tables:
            # 旺文社が活用表を省略している規則動詞は、POS の行から連用形を推す。
            # 例外（カ変/サ変/ナ変/ラ変）はここに来ない前提で、上二段だけ扱う。
            m = re.search(r"([アカサタナハマヤラワガザダバ])上二", " ".join(pos_texts))
            if m:
                row = m.group(1)
                renyou_cell = "ゐ" if row == "ワ" else _TO_I.get(kana_term[-1], "")
                if renyou_cell:
                    renyou = make_renyou(kana_term, renyou_cell)
                    add(renyou, renyou, kana_term, "動詞", "上二",
                        "WC", f"旺文社:{kana_term}",
                        f"表なし; pos={','.join(pos_texts)}; table-less fallback",
                        st_policy="classical")
                    continue
            review_add(kanji_term or kana_term, "",
                       f"活用表が取れない (pos={','.join(pos_texts)})",
                       f"旺文社:{kana_term}")
            continue

        for label, renyou_cell in tables:
            cls = classify_table(label)
            if not cls:
                # ラ四 など首期対象外の表は無視する。
                continue
            pos_class, row = cls
            kana_renyou = make_renyou(kana_term, renyou_cell)
            kanji_renyou = make_renyou(kanji_term, renyou_cell) if kanji_term else ""
            note_pos = f"表={label}; pos={','.join(pos_texts)}"

            if pos_class == "形容詞":
                conj = row
                flags = "WA"
                mod_k = choose_modern_target(hk.modern_adjective_candidates(kanji_term, conj),
                                             normal, morph, kanji_term)
                mod_j = choose_modern_target(hk.modern_adjective_candidates(kana_term, conj),
                                             normal, morph, kana_term)
                manual = MANUAL_MODERN_BY_KANA.get(kana_term)
                if manual and manual in normal:
                    mod_j = manual
                lemma_k = mod_k or mod_j or kanji_term or kana_term
                lemma_j = mod_j or mod_k or kana_term or kanji_term
                policy = "modern" if (mod_k or mod_j) else "classical"
                if kanji_renyou:
                    add(kanji_renyou, kana_renyou, lemma_k, "形容詞", conj,
                        flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
                add(kana_renyou, kana_renyou, lemma_j, "形容詞", conj,
                    flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
                continue

            conj = pos_class
            if pos_class == "上二":
                if not kana_renyou or kana_renyou[-1] not in WC_STRIP:
                    review_add(kanji_term or kana_term, "WC",
                               f"上二段の連用形末尾が想定外: {kana_renyou}",
                               f"旺文社:{kana_term}")
                    continue
                flags = "WC"
            else:  # 下二
                if row == "ア":
                    # kana head「え」は FULLSTRIP が必要になるため使わない。
                    # 漢字語幹（得）にだけ 0->る/れ/よ を当てる。
                    if not kanji_renyou or not kanji_term or hk.ends_with_kana(kanji_term):
                        review_add(kanji_term or kana_term, "WE",
                                   "ア行下二段で漢字語幹の連用形を特定できない",
                                   f"旺文社:{kana_term}")
                        continue
                    flags = "WE"
                    mod_k = choose_modern_target(hk.modern_verb_candidates(kanji_term, conj),
                                                 normal, morph, kanji_term)
                    mod_j = choose_modern_target(hk.modern_verb_candidates(kana_term, conj),
                                                 normal, morph, kana_term)
                    manual = MANUAL_MODERN_BY_KANA.get(kana_term)
                    if manual and manual in normal:
                        mod_j = manual
                    lemma = mod_k or mod_j or kanji_term
                    policy = "modern" if (mod_k or mod_j) else "classical"
                    add(kanji_renyou, kana_renyou, lemma, "動詞", conj,
                        flags, f"旺文社:{kana_term}", f"{note_pos}; kana head skipped",
                        st_policy=policy)
                    continue
                if not kana_renyou or kana_renyou[-1] not in WD_STRIP:
                    review_add(kanji_term or kana_term, "WD",
                               f"下二段の連用形末尾が想定外: {kana_renyou}",
                               f"旺文社:{kana_term}")
                    continue
                flags = "WD"

            # 漢字語幹が「寝」のように仮名語尾を持たない場合、WD/WC の
            # 接尾辞規則は適用できない（kana head も一文字で FULLSTRIP が必要）。
            # 得 は WE の 0->る/れ/よ で別扱い済み。
            # それ以外は零 okurigana 表面詞として W0 で 1 行だけ追加する。
            if kanji_renyou and flags in ("WC", "WD") and not hk.ends_with_kana(kanji_renyou):
                mod_k = choose_target(hk.modern_verb_candidates(kanji_term, conj), normal, morph)
                mod_j = choose_target(hk.modern_verb_candidates(kana_term, conj), normal, morph)
                modern = mod_k or mod_j
                # 候補が head 自身なら現代形ではない（来経→来経 など）。
                if modern in (kanji_renyou, kana_renyou):
                    modern = ""
                manual = MANUAL_MODERN_ZERO.get(kanji_renyou) or MANUAL_MODERN_ZERO.get(kanji_term or "")
                if manual and manual in normal:
                    modern = manual
                if kanji_term in CLASSICAL_ONLY_ZERO:
                    target, policy = kanji_term, "classical"
                elif modern:
                    target, policy = modern, "modern"
                else:
                    target, policy = (kanji_term or kanji_renyou), "classical"
                add(kanji_renyou, kana_renyou, target, "動詞", conj,
                    "W0", f"旺文社:{kana_term}",
                    f"{note_pos}; zero-okurigana W0", st_policy=policy)
                continue

            both = MANUAL_BOTH_BY_KANA.get(kana_term)
            if both:
                primary, alt = both
                add(kana_renyou, kana_renyou, primary, "動詞", conj,
                    flags, f"旺文社:{kana_term}", f"{note_pos}; manual both",
                    st_policy="both", st_target_alt=alt)
                continue

            mod_k = choose_modern_target(hk.modern_verb_candidates(kanji_term, conj),
                                         normal, morph, kanji_term)
            mod_j = choose_modern_target(hk.modern_verb_candidates(kana_term, conj),
                                         normal, morph, kana_term)
            manual = MANUAL_MODERN_BY_KANA.get(kana_term)
            if manual and manual in normal:
                mod_j = manual
            lemma_k = mod_k or mod_j or kanji_term or kana_term
            lemma_j = mod_j or mod_k or kana_term or kanji_term
            policy = "modern" if (mod_k or mod_j) else "classical"
            if kanji_renyou:
                add(kanji_renyou, kana_renyou, lemma_k, "動詞", conj,
                    flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)
            add(kana_renyou, kana_renyou, lemma_j, "動詞", conj,
                flags, f"旺文社:{kana_term}", note_pos, st_policy=policy)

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
                "st_policy": "modern",
                "st_target_alt": "",
                "flags": "WA",
                "source": f"part.txt:{line_no}",
                "note": "part.txt XA/xA supplement",
            })


def is_covered_v2(head: str, covered: set[str]) -> bool:
    if norm_word(head) in covered:
        return True
    override = V2_RENYOU_OVERRIDES.get(head)
    if override and norm_word(override) in covered:
        return True
    return any(norm_word(c) in covered for c in renyou_candidates(head))


def collect_review_from_v2(review_path: Path, review: list[dict[str, str]],
                           covered: set[str]) -> None:
    if not review_path.exists():
        return
    with review_path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            if row.get("category") != "only_v2":
                continue
            head = row.get("head", "")
            if is_covered_v2(head, covered):
                continue
            review.append({
                "head": head,
                "flags": row.get("flags", ""),
                "reason": row.get("reason", "") or "V2 单独，需要人工判定上二/下二",
                "source": f"v2_audit line {row.get('line', '')}",
            })


def dedupe_review(review: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, str]] = []
    for row in review:
        key = (row.get("head", ""), row.get("flags", ""), row.get("reason", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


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
    existing = {(r["head"], r["flags"]) for r in rows}
    for row in MANUAL_ROWS:
        key = (row["head"], row["flags"])
        if key not in existing:
            rows.append(dict(row))
            existing.add(key)
    covered = build_covered(rows)
    collect_review_from_v2(Path(args.v2_audit), review, covered)
    review = dedupe_review(review)

    rows.sort(key=lambda r: (r["flags"], r["head"]))
    out = Path(args.out)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[
            "head", "reading", "lemma", "pos", "conjugation",
            "st_targets", "st_policy", "st_target_alt", "flags", "source", "note",
        ], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    rev = Path(args.review)
    rev.parent.mkdir(parents=True, exist_ok=True)
    with rev.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["head", "flags", "reason", "source"],
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(review)

    counts = Counter(r["flags"] for r in rows)
    print(f"[info] master: {out} ({len(rows)} 行) {dict(sorted(counts.items()))}")
    print(f"[info] review: {rev} ({len(review)} 行)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
