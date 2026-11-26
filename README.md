# mazegaki-dic
Google日本語入力で使える漢直向けの交ぜ書き辞書を、GoldenDictで使えるHunspell辞書に変換します。<br/>
mecab-ipadic-2.7.0-20070801 の \*.csv から作成しています。

```bash
# 0. part.txt の源形を ICONV に合わせる（冪等）
python3 apply_iconv_to_dic.py ../hunspell_ja_JP/ja_JP.aff ja_JP.part.txt --plain --apply

# 1. 文語データ（初回・更新時）
python3 audit_v2.py
python3 build_bungo_master.py
python3 generate_bungo.py
python3 apply_bungo_patch.py

# 2. 現代語の交ぜ書き
python3 convert_with_conjugation.py
python3 sort_lines.py mazegaki_st.txt mazegaki_st_sorted.txt
python3 dedup_sorted.py mazegaki_st_sorted.txt mazegaki_st_sorted_dedup.txt

# 3. 結合と仕上げ
python3 merge_with_count.py ja_JP.part_bungo.txt mazegaki_st_sorted_dedup.txt ja_JP.dic
python3 apply_iconv_to_dic.py ../hunspell_ja_JP/ja_JP.aff ja_JP.dic --apply
python3 add_homonym_flag.py ja_JP.dic --apply
```

## ファイルの説明

### ipadic.maze.csv
ほぼフルサイズの交ぜ書き辞書です。

エントリの一例:
```
着包み	着包み	名詞	きぐるみ	--	BASE
着ぐるみ	着包み	名詞	きぐるみ
き包み	着包み	名詞	きぐるみ
きぐるみ	着包み	名詞	きぐるみ
着包み族	着包み族	名詞	きぐるみぞく	--	BASE
着包みぞく	着包み族	名詞	きぐるみぞく
着ぐるみ族	着包み族	名詞	きぐるみぞく
着ぐるみぞく	着包み族	名詞	きぐるみぞく
き包み族	着包み族	名詞	きぐるみぞく
き包みぞく	着包み族	名詞	きぐるみぞく
きぐるみ族	着包み族	名詞	きぐるみぞく
きぐるみぞく	着包み族	名詞	きぐるみぞく
着包みん	着包みん	名詞	きぐるみん	--	BASE
着ぐるみん	着包みん	名詞	きぐるみん
き包みん	着包みん	名詞	きぐるみん
きぐるみん	着包みん	名詞	きぐるみん

思い出す	思い出す	動詞サ行五段	おもいだす	--	BASE
思いだす	思い出す	動詞サ行五段	おもいだす
おもい出す	思い出す	動詞サ行五段	おもいだす

```

「よみ」と「単語」が一致しているエントリには「コメント」に ` -- BASE` と付加してあります。そこから次の `BASE` までが交ぜ書き展開されたエントリとなります。

新しい単語を追加した後、LibreOffice CalcでC列を1番目のキー、D列を2番目のキー、B列を3番目のキー、A列を4番目のキーとして並べ替えてください。

### convert_with_conjugation.py
ipadic.maze.csvをもとにmazegaki_st.txtを生成します。

### mazegaki_st.txt
GoldenDictで使えるHunspell辞書（の一部）。

エントリの一例:
```
着ぐるみ st:着包み
き包み st:着包み
着包みぞく st:着包み族
着ぐるみ族 st:着包み族
着ぐるみぞく st:着包み族
き包み族 st:着包み族
き包みぞく st:着包み族
きぐるみ族 st:着包み族
着ぐるみん st:着包みん
き包みん st:着包みん

思いだし st:思い出す
思いださ st:思い出す
思いだす st:思い出す
思いだそ st:思い出す
思いだせ st:思い出す
おもい出せ st:思い出す
おもい出し st:思い出す
おもい出す st:思い出す
おもい出さ st:思い出す
おもい出そ st:思い出す

```

### sort_lines.py
mazegaki_st.txtを並べ替えます。

### dedup_sorted.py 
重複した行を取り除きます。

### merge_with_count.py
python3 merge_with_count.py A B C<br/>

ファイルAとファイルBとをくっつけてファイルCを作ります。またファイルCの冒頭でファイルの行数を記入します。

## 文語（古文）支持

首期覆盖文語形容詞与上二段・下二段动词，使用 `ja_JP.aff` 的 `WA/WC/WD/WE/W0`。
`WA` 是ク/シク共用的形容詞旗标；`WC` 上二段（ヤ行 `い`、ワ行 `ゐ`）、
`WD` 下二段（ヤ行 `え`、ワ行 `ゑ` を含む）、`WE` ア行下二段（`得` など漢字語幹）。
ハ行上二・下二は連用形を歴史仮名の `-ひ` / `-へ` で建てるので、`WC` の
`ひ→ふる/ふれ/ふ`、`WD` の `へ→ふる/ふれ/ふ` がそのまま使える。
`W0` 是未定义标记（和 `Zz` 一样，绝不能在 aff 里定义），用于 `消`、`寝`、
`隠寝`、`来経`、`言出` 这类汉字语干：六个活用形表面相同，不需要任何词尾规则，
head 本身就是全部表面。不要写 `SFX W0 Y 0`；Hunspell 会因此停止加载后续 SFX。

- head 用連用形，例如 `熱く/WA st:熱い`、`あつく/WA st:あつい`、`奇しく/WA st:奇し`。
- `WA` 的 `[^し]く→し` 与 `しく→0` 让 `あつし`/`たのし` 继承 `st:`；`く→い`/`く→しい` 不做。
- `st:` 指向现代新字新假名、且没有 `st:` 的普通词条；交ぜ書き morph 词条不做最终目标。
- 同 head 不等于同词（例如 `熱く` 可能是動詞 `ほめく`），一律追加同 head 行，由 `Zz` 防丢词。
- 首期不做文语交ぜ書き；历史假名显式建行，不用多字符 ICONV。

### audit_v2.py

审计 `part.txt` 中的 `V2/v2`，输出 `build/v2_audit.tsv`。`V2/v2` 并不都是二段标记，
与现代化旗标混用的条目不自动迁移，只进入人工复核队列。

### build_bungo_master.py

从旺文社古語辞典 MDX 的見出し・品詞・活用表，加上 `part.txt` 中已有的 `XA/xA`
条目，生成 `bungo_master.csv`。`WE` 只用于汉字语干的ア行下二段（如 `得`），
`寝` 这类没有假名语尾、又需要全词剥离的条目会进入 `build/bungo_review.tsv`。

`--v2-dictionary build/v2_dictionary.tsv` 会把 `lookup_v2.py` 标为 `auto=1` 的
V2 終止形转成 `WC`/`WD` 連用形行：按末字和唯一行推 `連用形`，ワ行用 `ゐ/ゑ`；
ハ行 `-う` 先还原成歴史仮名終止 `-ふ`，再推 `-ひ` / `-へ`，继续使用
`WC`/`WD`。并在现代辞書形存在时写 `st_policy=modern`，否则回退到文語終止形。零
okurigana（`出来得`、`有り得`、`纏き寝`）和行冲突条目不会自动迁移，仍留在
review。

### modernize_st.py / st_modern.tsv

`st:` 目标统一使用现代假名表记（`head` 仍是历史假名连用形）。`modernize_st.py`
把历史假名的候选形拿去五部辞典里按见出词命中数比较，只有当现代假名候选
命中更多时才写入 `st_modern.tsv`；`おくふかい` 这类现代词不会被误转。

```bash
python3 modernize_st.py
python3 build_bungo_master.py --st-map st_modern.tsv
```

`build_bungo_master.py` 默认读取根目录的 `st_modern.tsv`，把
`st_targets`/`st_target_alt` 按映射归一。

### generate_bungo.py / apply_bungo_patch.py

`generate_bungo.py` 把 master 转成 `bungo_st.txt`；`apply_bungo_patch.py`
把 `bungo_st.txt` 追加到 `ja_JP.part.txt`，输出 `ja_JP.part_bungo.txt`。
只跳过完全相同的行，不按 head 合并。

`bungo_master.csv` 用 `st_policy` 决定 `st:` 的输出方式：

- `st_targets`：canonical 目标（`both` 时放现代目标）。
- `st_targets` 不管指向现代词还是文语词，都使用**现代假名表记**；`head` 可以是
  历史假名连用形，但 `st:` 后面不要写 `あざふ` 这类历史假名。现代词典的
  見出し通常按现代假名索引，`st:あざう` 比 `st:あざふ` 命中更多。
- `st_policy=modern` / `classical`：输出一行 `head/flags st:目标`。
- `st_policy=both`：输出两行同 head/flags 的行，分别 `st:` 现代目标和
  `st_target_alt` 里的古典目标；`st_target_alt` 为空时取 `st_targets` 的第二项。
- 每条目标单独一行，不把多个 `st:` 塞进同一行；GoldenDict-ng 的
  `collectWordForms()` 对每条 analysis 只取第一个 `st:`，分行才能两个都显示。
- head 与 `st:` 目标的书写类型要一致：汉字 head 指向含汉字目标，纯假名
  head 才指向纯假名目标。`消 → く` 这种汉字到单假名的跳转会带出
  `く【苦】`、`く【九】` 等同名词头。
- `generate_bungo.py` 默认汇总书写类型不一致的条目；加 `--strict-script`
  时遇到不一致直接失败。现有 master 还有历史遗留的 kana head → kanji st
  回退，所以严格模式要等这批数据清理后再接入 CI。

### historical_kana.py

旺文社的 kana 見出し（歴史的仮名遣い）を正規化し、文語形から現代辞書形候補
（`熱し→熱い`、`受く→受ける`、`得→得る` など）を作る補助モジュール。
一般の現代仮名→歴史仮名変換は行わない。

### validate_st_targets.py / check_bungo_coverage.py

- `validate_st_targets.py`：用 `mdict-utils` 遍历五部电子辞典，输出 `st:` 目标的覆盖矩阵。
- `check_bungo_coverage.py`：用 `hunspell_probe` 比较 baseline 与 candidate，
  `only_baseline` 不为 0 时不应退场旧 `XA…Xx`。

### lookup_v2.py

用七部电子辞典解析 `build/v2_review_baseline.tsv` 里固定的 V2/v2 基线：

```bash
python3 lookup_v2.py
```

- 词头同时尝试 `う / ふ` 历史假名变体；
- 解析 `@@@LINK=`，把链接目标里的活用型也算进来；
- 只有「活用型唯一、行也唯一」且词头以假名结尾时才标 `auto=1`（`WC`/`WD`）；
- `四段`、`五段`、`上一`、`下一`、`上二+下二`、多行、无 POS、零 okurigana
  等一律 `auto=0`，只记录候选，不自动迁移；
- 输出 `build/v2_dictionary.tsv`，供人工复核；`auto=1` 条目会由
  `build_bungo_master.py --v2-dictionary` 自动转入 master。

### apply_iconv_to_dic.py

`ja_JP.aff` の `ICONV`（旧字体・繁体→新字体）に合わせて、`.dic` と
`ja_JP.part.txt` の見出しを折り畳みます。ICONV は**入力**側で効くため、旧字体の
ままの行は引けなくなります（`spell()` では気付けません）。

```bash
python3 apply_iconv_to_dic.py ../hunspell_ja_JP/ja_JP.aff ja_JP.part.txt --plain --apply
python3 apply_iconv_to_dic.py ../hunspell_ja_JP/ja_JP.aff ja_JP.dic --apply
```

冪等なので、`ICONV` を変えたときだけでなく毎回実行して構いません。生成後の
`ja_JP.dic` に掛けたあと `add_homonym_flag.py` を実行してください（折り畳みで
同じ head が増えることがあるため）。

### add_homonym_flag.py
python3 add_homonym_flag.py ja_JP.dic --apply<br/>

同じ head が複数行ある場合、その**すべての行**に未定義フラグ `Zz` を付けます。
hunspell 1.7.3–1.7.6 の `HashMgr::add_word()` は「同 head・affix flag なし」の行を
`HENTRY_DATA`（`st:` など）を比較せず重複として捨てるため、たとえば

（両行に異なる flag が既にある場合は flag だけで区別できますが、スクリプトは
一律に `Zz` を付けるので、追加されても問題ありません。）

```
青み st:青味
青み st:青身
```

の片方が静かに消えます（`spell()` は true のままなので気付けません）。
flag が付いていれば `next_homonym` 側に回り、両方残ります。

`Zz` は **ja_JP.aff で定義しないこと**（定義すると語形派生が始まる）。`FLAG long` なので
2 文字が必要です。`Xx`/`xx` は形容詞規則として既に使われているため借用できません。
既定は dry-run、`--apply` で書き込み（`.bak` を自動作成、冪等）。

**hunspell 1.7.3–1.7.6 が現役でなくなったら（各ディストリ LTS を含む）、
この工程ごとパイプラインから削除してよいです。**

