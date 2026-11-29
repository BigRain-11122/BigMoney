# 两条答案簿负控只会说"没问题"——沉默的两种成因与一个可落的补丁（r2312-c2 bm-c）

**本轮处境**：同树另有宿主（pid 52748，interactive）正在跑 r2312（06:08–06:33 分批跑 S6 腿 + 两轮冒烟，
`smoke_test.py` 到 06:14 仍是被它改脏的）。按 r1907/r1927 同树多宿主律，本窗**只落新增文件面**，
不改共享面、不重跑 S6 链、不动它手上的 `smoke_test.py`。本条记录的是我在只读面上量到的东西。

## 现象

2026-11-30T06:33:37 的冒烟（`logs/smoke_legs.json`，822 腿 / 815 过 / 6 红 / 1 未验证）里两条：

```
product: the answer-book predicate speaks when a blocker moves         negative control: []
product: the answer-book predicate speaks when a price is dropped     negative control: []
```

两者把 `ceo_page_answer_book_problems(face_override=...)` 的结果断言成"至少一条"，
结果都是空表。空的成因不是谓词坏了，谓词的正向腿同一次运行是绿的。

## 量到的成因（一）：整对的代次错开，谓词在那里就 return 了

`ceo_page_answer_book_problems` 自己写明了这个短路：页面 JSON 的 `answer_book.generated`
与答案簿的 `generated` 不等时，"唯一还验得了的事"是页面印没印它引的那一趟，然后直接返回。

实测：

| 面 | 值 |
|---|---|
| `docs/live_usage/LIVE-latest.json` → `answer_book.generated` | `2026-11-30T03:27:24+08:00` |
| `results/bench_verdict_book.json` → `generated` | `2026-11-30T06:22:29+08:00` |

答案簿在链尾重建、页在它之前写，这是设计使然（页面自己那行也这么印）。于是**活树里大多数时候**
这两条负控都跑不到它本该问的那一步——负控变成"永远绿"，与被测行为无关。

## 量到的成因（二）：控制项挂在活面的当前判词上（今天是潜在雷，未爆）

控制项只覆盖 `to_order`，`rows` 仍取答案簿的；循环里 `if not live: continue`。
若某张卡的 CANDIDATE 行没了，这条负控同样静默。实测今天没爆：

| 卡 | 答案簿行数 | 其中 CANDIDATE |
|---|---|---|
| `basis_timing_size` | 1 | 1 |
| `census_commodity` | 14 | 2 |

把 `rows` 换成空表再跑（这是"雷"的演示，不是断言）：`basis_timing_size` 回空表；
`census_commodity` **没回空表**，它漏出来的是

```
section does not print today's orderable count (1)
```

——一条与这张卡、与"价格"都无关的话。而套件第一条负控的断言是 `len(_neg105) >= 1`，
**这条错误理由的话就能让它判绿**。这是比"静默"更坏的一档：假绿。

## 补丁（自包含、可一步落）

控制项自带它要测的那张卡的 `CANDIDATE` 行，并带上页面实际引的那一代次；断言从"至少一条"
收紧到"点名的这句 + 点名的对象"：

```python
_pg = (json.load(open(os.path.join(PATHS.root, 'docs', 'live_usage', 'LIVE-latest.json'),
                      encoding='utf-8')).get('answer_book') or {}).get('generated')
_neg105 = ceo_page_answer_book_problems(face_override={
    'generated': _pg,
    'rows': [{'id': 'basis_timing_size', 'disposition': 'CANDIDATE'}],
    'to_order': {'basis_timing_size': [{'what': '可下单条件',
                  'text': '成本按声明的 bp 计。今天卡在：券商专线没通'}]}})
check('product: the answer-book predicate speaks when a blocker moves',
      any('does not say' in p and '券商专线没通' in p for p in _neg105),
      'negative control: %r' % (_neg105,))
```

同形改第二条（`census_commodity` + `any('drops its price' in p and '值得一次复验' in p ...)`）。

## 本轮落的实物

- `scripts/smoke_negcontrol_vacuity.py`（新）：把上面三件事做成可跑的测量面——
  跑套件原样的两条控制、点出沉默成因、跑修正后的控制、并打印可落的补丁；
  自带 13 腿离线自检（含"只点名不点对象不算通过""空表不算通过""换感情景不算通过"三条自身负控）。
- `results/smoke_negcontrol_vacuity.json`（新）：`verdict=VACUOUS_AND_FIX_SPEAKS`，
  两条修正控制都说了该说的那句话。
- 三条命令：`selftest` 13/13 rc0；`run` rc0；`check` rc0。

## 没做的事（如实记）

- **没改 `smoke_test.py`**：它这一窗属于对端（06:14 仍脏）。补丁以文本形式落在产物面里，
  谁接这轮谁一步落；落完这两条红应转绿，且从此不怕答案簿换判词。
- 另外两条红（`idle cash` / `carry 0` 的 r1781 自印戳）是**页面落后一趟**，正解是重画 CEO 页；
  本窗按律不碰共享面，留给拥有该轮的宿主。第六条（`chain contract-word audit` STALE）同理。
- 本面未接进 `Tools/s6_chain_bmc.py`（禁改共享面）；下个能改链的窗口应加一腿：
  `smoke_negcontrol_vacuity.py check`，漂移文案自带 STALE。
