# AGENTS.md

## 绝对不要用本机 hunspell CLI 验证日文/中文

本机 Hunspell 1.7.2 的 CLI 对 CJK 汉字有 bug，`hunspell -m` 的
`spell`、`stem`、`analyze` 结果不可信，甚至会对汉字直接空输出。参见：

- https://mumulhl.eu.org/Ciyue/zh/internals/word-forms.html

复现（中文词典）：

```bash
printf '发\n' | hunspell -d /home/yx/git/hunspell_zh_CN/zh_CN -m
# 空输出

printf '发\n' | tools/hunspell_probe \
  /home/yx/git/hunspell_zh_CN/zh_CN.aff \
  /home/yx/git/hunspell_zh_CN/zh_CN.dic
# 发	1	發;髮
```

验证 `.aff` / `.dic` 时只使用：

1. `tools/hunspell_probe`（libhunspell C++ API，输出 `word<TAB>spell<TAB>st...`）
2. 直接调用 libhunspell API 的 `spell()` / `analyze()` / `stem()`
3. GoldenDict-ng 或 Ciyue 的实际查词行为

不要根据 `hunspell -m`、`hunspell -l` 或 CLI 的 `spell` 输出判断对错，也不要
根据 CLI 是否报错来判断 `.aff` 是否解析成功；这些结果可能是 CLI 自身的 bug。

## Hunspell 版本兼容

CLI 里至少有三层编码：

- `dic_enc`：词典 `.aff` 的 `SET`
- `io_enc`：CLI 读入的文本/输入流编码（文件、stdin 或 `-i`）
- `ui_enc`：终端/locale 编码（`LANG` / `LC_CTYPE`）

1.7.2 的 `-m` / `-s` 把输入词按 `io_enc` 原样打印，却把 stem 转成
`ui_enc`；CJK 下两边不一致会乱码或空输出。修复是 `8d53903`
（Resolves #186），从 **1.7.4** 起包含。

1.7.3 又引入了 [`hunspell#1171`](https://github.com/hunspell/hunspell/issues/1171)：
`HashMgr::add_word()` 把「同 head、无 affix flag」的行当重复，不比较
`HENTRY_DATA`，于是：

```text
发 st:發
发 st:髮
```

只留第一行，`髮` 静默消失；`spell("发")` 仍是 true。workaround 是给同 head
多行加未定义的两字符旗标（本项目用 `Zz`，`hunspell_zh_CN` 用 `Xx`）。

| 版本 | CLI 汉字输出 | #1171 |
|---|---|---|
| ≤ 1.7.2 | 坏 | 无 |
| 1.7.3 | 坏 | 有 |
| 1.7.4–1.7.6 | 已修 | 仍有 |
| ≥ 1.7.7（含 `cca6830`） | 已修 | 已修 |

`cca6830` 在 v1.7.6 之后，目前没有 release 包含它。因此在所有目标运行库
都 ≥ 1.7.7 之前：

- 不要移除 `Zz` / `Xx` workaround；
- 验证必须看 `analyze()` / `stem()`，不能只看 `spell()`。
- 同一个 head 需要多个 `st:` 时，写成多行同 head；不要在一行里写多个 `st:`。
  1.7.3–1.7.6 会丢同 head 的无旗标行，而 GoldenDict-ng 对每条 analysis 只取
  第一个 `st:`。两行如果已有**不同**的 flag（如现代 5A 与文语 `4A4I4E`），flag
  本身已经能区分，`Zz` 可以省略；如果 flag 相同或为空，仍要加 `Zz`。
  统一加也没有坏处，只要 `Zz` 在 aff 中未定义。

## 常用验证命令

```bash
python3 lint_aff.py ../hunspell_ja_JP/ja_JP.aff
cut -f1 tests/bungo_forms.tsv | tools/hunspell_probe ../hunspell_ja_JP/ja_JP.aff ja_JP.dic
python3 check_bungo_coverage.py \
  --baseline ../hunspell_ja_JP/ja_JP.dic \
  --candidate ja_JP.dic \
  --aff ../hunspell_ja_JP/ja_JP.aff \
  --probe tools/hunspell_probe
```

## 生成链

按 `README.md` 的顺序执行。`ja_JP.dic` 是构建产物（本仓库忽略），
最终复制到 `../hunspell_ja_JP/ja_JP.dic`；`ja_JP.aff` 只留在
`hunspell_ja_JP`，不要反向复制。

人工复核过的二段/零 okurigana 行写到 `nidan_manual.tsv`，由
`build_bungo_master.py --nidan-manual` 读取；不要把 `bungo_review.tsv`
的未确认行直接批量标 `auto=1`。同音异词、同源但非直接现代形、以及
零 okurigana 都需要在文件里显式给 `renyou` / `flags` / `st_targets`。

## 文语 head/st 约定

- `head` 用历史假名的連用形，再交给 `WA` / `WC` / `WD` / `WE` / `W0` 派生。
- `st:` 目标是辞典里实际存在的 head 写法。纯假名目标用**现代假名**；
  汉字混写目标保留该 head 的假名部分，不能机械把所有混写目标都改成现代
  假名。`head` 可以是 `おもひ...`、`あざへ`，但纯假名 `st:` 不应写
  `おもひ...`、`あざふ`。例: `おもひぐまなく/WA st:おもいぐまなし`、
  `あざへ/WD st:あざう`（只写古典；`あざなう` 是同源词，不是直接现代形，
  不写 `st:`）、`崇へ/WD st:崇ふ`。
- 用 MDX 的 exact-key 检索和正文核对验证过：
  `あがまう` 5/5、`あざう` 5/5；`崇ふ` 3、`崇う` 0；
  `思ふ` 5、`思う` 5、`おもう` 5；`落ちる` 4、`落つ` 5；`糾う` 3。
  所以不能只按“有没有汉字”判断历史/现代，必须看 target 是否是实际 head；
  纯假名才统一现代假名，混写以该辞书 head 为准（常见历史 `崇ふ`，也存在
  现代 `思う`/`落ちる`）。
- exact-key 命中只证明这个写法存在，**不证明是同词、同读音、同品词**。
  例如 `あざう` 的正文是 `あざ・う【糾ふ】〔あざふ〕動ハ下二`，而
  `あざなう` 是另一个现代词 `あざな・う【糾う】〔あざなふ〕動ワ五（ハ四）`；
  `糾う` 这个 key 在部分辞典里只是指向 `あざう` 的链接。给 `あざへ/WD`
  写 `st:` 时只能指向 `あざう`，不能因为 `糾う` 能搜到就改指
  `あざなう`。`思う`（现代）和 `思ふ`（古典）同理，按词条身份选，不能
  只看字面。
- `st:` 不是“必须指向现代词”，也可以指向古典形；要求只是现代假名。
  同一 head 同时要现代形和古典形时分行写，并各自带 `Zz`。例:
  `あふれ/WD st:あふれる`、`あふれ/WD st:あふる`、`あふる/4A4I4E st:あふる`。
  既有实例: `あがまへ/WDZz st:あがまう` 和 `あがまへ/WDZz st:あがまえる`，
  前者是古典形，后者是现代形。
- `st:` 不是释义里的现代同义词。`あおる` 只是「煽る」的现代说明，不是
  `あふる` 的直接词形，所以 `あふる/4A4I4E st:あふる`，不要写 `st:あおる`。
  同理，`あがめる` 这类解释性现代词也不写进 `st:`；只有直接对应的辞书形
  （如 `あがまへ` 对 `あがまえる`）才写。
- 四段/五段同形只是表面重合，不是同一个 lexeme。现代 5A 能接 `立たぬ`，
  但不能接文语完了的 `立ちぬ`；若以后要支持 `立ちぬ` 这类词缀，不能只靠
  现代五段，必须保留/新增 `4A4I4E` 行，并另做文语助动词的 suffix/compound 层。
- `4A/4I/4E` 是終止形 head 的四段规则，已补到カ/ガ/サ/タ/ナ/バ/マ/ラ/ハ行。
  文語四段没有ヤ行、ワ行；不要为它们造 `4W` 或类似规则。`4A` 既有的
  `う→は/ひ/へ` 是ハ行系的表记处理，不要拿来接ワ行四段。
- ハ行上二/下二不需要 `WF`/`WG` 一类的专用旗标。連用形写 `ひ` / `へ`，
  `WC` 的 `ひ→ふる/ふれ/ふ` 和 `WD` 的 `へ→ふる/ふれ/ふ` 已经覆盖。
  `part.txt` 里ハ行 `-う` 是现代假名输入，建 head 前先还原成历史假名 `-ふ`。
- `st:` 不能机械做 `ひ→い`、`ふ→う` 替换。`おくふかく` 的 `st:おくふかい`
  必须保留，`おくうかい` 不是辞典见出词。
- `lookup_v2.py` 只从 `〔他ヤ下二〕` 这类品词注記取活用型，不要扫描整段正文；
  否则 `あたゆ` 的语源说明「ハ行下二段動詞『あたふ』から転じて」会被误当成
  另一个ハ行活用，制造假的ヤ/ハ行冲突。
- `modernize_st.py` 用五部辞典的见出词命中数生成 `st_modern.tsv`；
  `build_bungo_master.py` 默认读取该表并应用到 `st_targets` / `st_target_alt`。
  只转换辞典里存在的现代假名候选；映射表会保留旧映射，重复运行不要清空。
- 二段动词的现代/古典双 `st:` 由 `audit_nidan_both.py` 生成 `nidan_both.tsv`；
  只有确认了双方词条和交叉引用的行才设 `st_policy=both`，未确认的留在
  `build/nidan_both_audit.tsv`，不要直接批量猜。
- 未确认行按 `action` 处理：`set_policy_classical` 只改 policy（target 已是
  文语品词）；`use_classical` 才按 `suggested_st` 回退目标；`check_crossref`
  是确认同一 lexeme 后才设 `both`。`build/nidan_both_review.tsv` 的
  `terminal_docs` / `modern_docs` 只是词头命中，不是同词保证，仍要看正文。
  同一个词若有汉字 head 和纯假名 head，`both` 的 `st_target_alt` 必须分别
  保持对应书写：`仕へ/WD` 用 `st:仕ふ` + `st:仕える`，`つかへ/WD` 用
  `st:つかう` + `st:つかえる`；不要给汉字 head 写纯假名 alt。

## 文语旗标注意

`Zz` 和 `W0` 都必须保持未定义。尤其不要写 `SFX W0 Y 0`：Hunspell 解析到
零规则头后会停止加载后续 SFX，导致 `WA/WC/WD` 等派生全部失效。
