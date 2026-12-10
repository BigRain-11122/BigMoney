# 冒烟内联腿地图（哪几条腿能单独重问，剩下的要先搬什么）

generated 2026-12-09T00:11:22+0800 ｜ source=smoke_test.py sha256 4efdb9daadee…
｜ 腿 738：声明式 397 / 内联 341（ready 285 · one_hop 24 · chained 32）

本表只读源码，不改冒烟、不跑脚本。`shape` 的含义：

- `ready`：块内只读模块级名字 —— 代码上可原样搬出（仍要给它一个 check 入口）；
- `one_hop`：读到 main() 的局部变量，但那些变量所在的语句自身不再读别的局部；
- `chained`：连局部变量都在读别的局部，搬之前要先把读取链造成夹具。

**先看有判决的腿**：排在最前的几行带判决，来自 `results/smoke_red_recheck.bm-c.json` —— 那是「红且没有独立命令」的实测集合；
其余内联腿只是盘点，不代表现在有问题。

## 按搬动成本排序（main 局部依赖少的先搬）

| # | 腿 | shape | main 局部依赖 | smoke_test.py 行 | 最近判决 |
|---|----|-------|---------------|------------------|----------|
| 1 | config: every NAV date is re-derived from that instrument's own price path | ready | — | 10258-10265 | — |
| 2 | config: every cap face is on the chain with a check, in DAG order | ready | — | 14238-14249 | — |
| 3 | config: every face that prints a premium can name its session | ready | — | 10204-10217 | — |
| 4 | config: every leg on the ticket says which day its NAV is from | ready | — | 10272-10295 | — |
| 5 | config: every published JSON face opens and holds no repeated key | ready | — | 10331-10344 | — |
| 6 | config: no CEO-facing page prints one measurement twice | ready | — | 10173-10193 | — |
| 7 | config: no card or digest carries a control character | ready | — | 10129-10142 | — |
| 8 | config: no card or digest carries an eaten path prefix | ready | — | 10153-10166 | — |
| 9 | config: no checked face was left without a writer leg | ready | — | 10305-10320 | — |
| 10 | config: no premium is priced in CNY against another session's NAV | ready | — | 10228-10250 | — |
| 11 | config: no tracked blob carries a conflict-marker fragment | ready | — | 10111-10121 | — |
| 12 | config: the cap-vs-book producer runs before the faces that quote it | ready | — | 14212-14228 | — |
| 13 | config: the card ledger guard sees every card heading level | ready | — | 10364-10384 | — |
| 14 | config: the staged JSON claw passes its own legs | ready | — | 10345-10356 | — |
| 15 | env: core deps | ready | — | 991-999 | — |
| 16 | fleet: GPU face leg wired into the S6 chain | ready | — | 7141-7153 | — |
| 17 | fleet: GPU face self-consistent on heartbeat | ready | — | 7141-7153 | — |
| 18 | fleet: a hostage lane nobody can pick up is named as a decision | ready | — | 5827-5853 | — |
| 19 | fleet: a killed child is told apart from a child that said no | ready | — | 7653-7663 | — |
| 20 | fleet: a lane green inside its own window says so on every face | ready | — | 6344-6407 | — |
| 21 | fleet: a lane that appended nothing still says whether it reaches the last session | ready | — | 6105-6201 | — |
| 22 | fleet: a lane that declares its stand-in is not uncertified | ready | — | 5793-5807 | — |
| 23 | fleet: a lane that names its collector is not told nothing can be done | ready | — | 6202-6250 | — |
| 24 | fleet: a lane whose clock is the statute is judged on the statute | ready | — | 6036-6104 | — |
| 25 | fleet: a lane whose clock is the statute reaches the page | ready | — | 6279-6343 | — |
| 26 | fleet: a panel newer than its envelope is not a stall | ready | — | 5768-5792 | — |
| 27 | fleet: a panel tail read by sample is certified against a full scan | ready | — | 5854-5989 | — |
| 28 | fleet: a partial-index commit cannot silently shrink the tree | ready | — | 7620-7640 | — |
| 29 | fleet: a stand-in declared in the old shape is named, not trusted | ready | — | 5808-5826 | — |
| 30 | fleet: bm-a's chain runner is the shared leg list, not a snapshot | ready | — | 9478-9494 | — |
| 31 | fleet: health writer runs before the panel that reads it | ready | — | 7254-7302 | — |
| 32 | fleet: heartbeat epoch fields present | ready | — | 7128-7140 | — |
| 33 | fleet: machine-health face is machine-keyed, not a nesting generator | ready | — | 7168-7176 | — |
| 34 | fleet: machine-health gate leg wired into the S6 chain | ready | — | 7254-7302 | — |
| 35 | fleet: oversight writer's deployed copy tracks its source | ready | — | 7213-7253 | — |
| 36 | fleet: panel carries the machine-health verdict, not a row count | ready | — | 7254-7302 | — |
| 37 | fleet: the board page carries the full scan's holder count | ready | — | 5990-6035 | — |
| 38 | fleet: the tree-shrink push gate is installed in both repos | ready | — | 7641-7649 | — |
| 39 | fleet: this repo's last 20 commits lost no tree | ready | — | 7620-7640 | — |
| 40 | harness: a page behind its ticket's quote session is named, never called a lie | ready | — | 1094-1106 | — |
| 41 | harness: the funding leg forgives a trip stamp, never a real gap | ready | — | 1050-1061 | — |
| 42 | harness: the risk-tape leg judges the panel's own day, not its newest one | ready | — | 1067-1086 | — |
| 43 | memory: CODELY.md structure intact | ready | — | 7601-7619 | — |
| 44 | meta: a page is certified against the one build it names, not across two | ready | — | 6251-6278 | — |
| 45 | paper: pipeline selftest | ready | — | 2175-2181 | — |
| 46 | pool: the deliverable reconciliation runs before anything counts pool ready | ready | — | 7576-7600 | — |
| 47 | product: CPU work-hours are recomputable and every batch names a file | ready | — | 15052-15119 | — |
| 48 | product: E196 carrier verdict is recomputable from its own gate | ready | — | 8819-8849 | — |
| 49 | product: E198 cross-panel verdict is recomputable from its own gate | ready | — | 8850-8880 | — |
| 50 | product: E199 detection floor is recomputable from its own gate | ready | — | 8937-8979 | — |
| 51 | product: E222 sign-PIT verdict is recomputable from its own gate | ready | — | 5298-5315 | — |
| 52 | product: E223 sign-enum verdict is recomputable from its own arm table | ready | — | 5321-5338 | — |
| 53 | product: E224 sign-ordering transfer is recomputable from the per-period table | ready | — | 5343-5367 | — |
| 54 | product: E227 sign ordering across cells is recomputable from the per-cell arm tables | ready | — | 5429-5451 | — |
| 55 | product: E229 the quotable subset is priced against the full vector | ready | — | 5456-5476 | — |
| 56 | product: E236 the sign-vector re-selection procedure is priced | ready | — | 5481-5508 | — |
| 57 | product: E246 drawdown band reaches both trading pages | ready | — | 4854-4885 | — |
| 58 | product: E271 the width ruler reaches both order documents | ready | — | 4959-4991 | — |
| 59 | product: E272 each sheet says what its pairing could have detected | ready | — | 5040-5067 | — |
| 60 | product: E298 concentration face re-derives its own verdict, and its sleeve arm really carries the top names | ready | — | 5266-5293 | — |
| 61 | product: ETF book registry published | ready | — | 4766-4776 | — |
| 62 | product: ETF live-book cash leg is priced off the repo panel's own close | ready | — | 9027-9477 | — |
| 63 | product: ETF live-book page says how many independent bets the holdings are | ready | — | 9027-9477 | — |
| 64 | product: a book face cannot be green on a panel it no longer measures | ready | — | 15125-15180 | — |
| 65 | product: a copy that lags its own lane reaches the page, the board line and the printed run | ready | — | 6469-6497 | — |
| 66 | product: a de-levered book is told apart from a well-timed one | ready | — | 11925-11987 | — |
| 67 | product: a declared starting book is named as a declaration on both faces | ready | — | 4539-4581 | — |
| 68 | product: a fixed fraction is only an adoption if it survives out of sample | ready | — | 11997-12056 | — |
| 69 | product: a lane green inside its own window says how much slack is left on the board, not only on the board's markdown | ready | — | 6504-6531 | — |
| 70 | product: a lane takeover declares whose disk holds the rows | ready | — | 5716-5767 | — |
| 71 | product: a page section on an older bar is a note off the writer, a red on it | ready | — | 11894-11917 | — |
| 72 | product: a restated forward bar says how far the chain moved | ready | — | 15210-15264 | — |
| 73 | product: a rewritten mark keeps the value it replaced | ready | — | 15183-15207 | — |
| 74 | product: a stale swap leg says who can move it, and a leg with its own producer is not told to wait for a file | ready | — | 6861-7109 | — |
| 75 | product: a survival verdict stands on a reproduced shared cell | ready | — | 7336-7359 | — |
| 76 | product: astock panel states its coverage, not just its date | ready | — | 7110-7127 | — |
| 77 | product: both priced blocks name the roll mask they were measured under (r1694) | ready | — | 2242-2255 | — |
| 78 | product: both reader faces state which price panel their numbers sit on | ready | — | 10943-11017 | — |
| 79 | product: card amount column is executable money | ready | — | 4639-4668 | — |
| 80 | product: card reconciles its two 2015-2019 readings | ready | — | 4621-4634 | — |
| 81 | product: carry always-on price (selftest) | ready | — | 2597-2603 | — |
| 82 | product: carry capacity lots (selftest) | ready | — | 2624-2630 | — |
| 83 | product: carry capacity lots (size re-derived from today's panel) | ready | — | 2631-2636 | — |
| 84 | product: carry decision face (selftest) | ready | — | 2642-2648 | — |
| 85 | product: carry decision face (the five ranges add up to one answer) | ready | — | 2649-2654 | — |
| 86 | product: carry roll-step reversal (is the roll-day step paid later) | ready | — | 2613-2620 | — |
| 87 | product: carry roll-step reversal (selftest) | ready | — | 2606-2612 | — |
| 88 | product: carry sleeve funding line (every number re-derived) | ready | — | 2557-2568 | — |
| 89 | product: carry sleeve funding line (selftest) | ready | — | 2550-2556 | — |
| 90 | product: carry sleeve integer ladder (every cell re-derived) | ready | — | 2496-2507 | — |
| 91 | product: carry sleeve integer ladder (selftest) | ready | — | 2489-2495 | — |
| 92 | product: carry sleeve margin arm (selftest) | ready | — | 2585-2591 | — |
| 93 | product: carry sleeve sizing ruler (every consequence re-derived) | ready | — | 2519-2530 | — |
| 94 | product: carry sleeve sizing ruler adopted (selftest) | ready | — | 2512-2518 | — |
| 95 | product: carry-vs-ETF swap rulers (face re-derived from its inputs) | ready | — | 2667-2673 | — |
| 96 | product: carry-vs-ETF swap rulers (selftest) | ready | — | 2660-2666 | — |
| 97 | product: cash placement is reconciled against the book, and an unread account is not a zero gap | ready | — | 9027-9477 | — |
| 98 | product: cash-leg ladder verdict is the panels' own rolls, not a typed-in answer | ready | — | 9027-9477 | — |
| 99 | product: closed-axes face refuses a missing axis (selftest 19 legs) | ready | — | 2335-2341 | — |
| 100 | product: closed-axes verdict re-derived from the four faces it quotes | ready | — | 2342-2347 | — |
| 101 | product: dashboard carries the marks coverage gap | ready | — | 5679-5715 | — |
| 102 | product: data lag audit face published | ready | — | 5618-5627 | — |
| 103 | product: data lane freshness board agrees with the lanes and the calendar | ready | — | 6614-6757 | — |
| 104 | product: every face a reader holds says whether the width's family was one world | ready | — | 11113-11206 | — |
| 105 | product: every index panel reaches the futures panel's last bar | ready | — | 2748-2791 | — |
| 106 | product: every lane names one host before any task is re-enabled | ready | — | 6764-6799 | — |
| 107 | product: every marks hole carries a cause from the lane's own ownership contract | ready | — | 5661-5678 | — |
| 108 | product: flip-rate arms cut flips, not exposure, and the cut is priced | ready | — | 9654-9704 | — |
| 109 | product: futures TSMOM face is current, capped and not an order | ready | — | 9495-9554 | — |
| 110 | product: futures TSMOM shadow face keeps its sizing rules | ready | — | 9495-9554 | — |
| 111 | product: futures contract panel has a producer (selftest 8 legs) | ready | — | 2319-2325 | — |
| 112 | product: futures contract refresh re-derived from the panel | ready | — | 2326-2330 | — |
| 113 | product: futures overlay sweep keeps its blend arithmetic | ready | — | 9555-9581 | — |
| 114 | product: how long a holder waits under water, re-derived from the published rows | ready | — | 12370-12412 | — |
| 115 | product: index daily panel has a producer (selftest) | ready | — | 2741-2747 | — |
| 116 | product: index-futures carry desk sheet (selftest) | ready | — | 2443-2449 | — |
| 117 | product: index-futures proxy noise (selftest 21 legs) | ready | — | 2298-2304 | — |
| 118 | product: index-futures proxy noise re-derived | ready | — | 2305-2309 | — |
| 119 | product: index-futures roll cost measured (selftest 24 legs) | ready | — | 2354-2360 | — |
| 120 | product: index-futures roll gaps (selftest 17 legs) | ready | — | 2286-2292 | — |
| 121 | product: index-futures roll-gap states re-derived | ready | — | 2310-2314 | — |
| 122 | product: live paper book states its price lag | ready | — | 6847-6860 | — |
| 123 | product: marks coverage face names its holes | ready | — | 5644-5660 | — |
| 124 | product: moving money between the books is priced, and a tie is not a gain (r2176) | ready | — | 1456-1506 | — |
| 125 | product: one lot is priced beside the fee floor, and the page prints it | ready | — | 12862-12920 | — |
| 126 | product: open-fill gate names its evidence tier and the bar tier's prices are the bars' | ready | — | 6800-6846 | — |
| 127 | product: overlay breakeven is recomputable from its own ladder | ready | — | 9582-9612 | — |
| 128 | product: overlay no-trade band is priced on both sides of the trade | ready | — | 9613-9653 | — |
| 129 | product: overlay sweep sells risk and publishes the equal-risk reading | ready | — | 9555-9581 | — |
| 130 | product: prior-signs face re-derives its verdict and the prior key is the textbook key | ready | — | 5374-5401 | — |
| 131 | product: roll cost does not claim a verdict it cannot have (r1698) | ready | — | 2361-2390 | — |
| 132 | product: roll tenor prices both policies (selftest 27 legs) | ready | — | 2396-2402 | — |
| 133 | product: roll tenor re-derives from the contract panel | ready | — | 2403-2407 | — |
| 134 | product: shock face prices its shocks off its own beta and ticket | ready | — | 9027-9477 | — |
| 135 | product: staggered book states when each sleeve next turns | ready | — | 5607-5617 | — |
| 136 | product: the CEO page carries today's actions, not only the full build | ready | — | 14586-14669 | — |
| 137 | product: the CEO page prices the book's idle cash (r1908) | ready | — | 14387-14428 | — |
| 138 | product: the CEO page prices the carry book's zero (funding line) | ready | — | 14317-14380 | — |
| 139 | product: the CEO page prices the cash the sheet leaves behind | ready | — | 14676-14724 | — |
| 140 | product: the CEO page prices the whole book in one line | ready | — | 13977-14047 | — |
| 141 | product: the CEO page prints what following the book means tomorrow (lots + cash) | ready | — | 14478-14525 | — |
| 142 | product: the CEO page says what part of the build order is premium | ready | — | 14532-14578 | — |
| 143 | product: the CEO page shows where the six signs came from and what peeking pays | ready | — | 5405-5424 | — |
| 144 | product: the CEO page's sections each name the bar they were priced on | ready | — | 11793-11845 | — |
| 145 | product: the CEO-page quote audit runs after the pages it audits | ready | — | 7392-7402 | — |
| 146 | product: the CEO-page quote gate runs after the sweep and owns a baseline | ready | — | 7403-7420 | — |
| 147 | product: the Chinese CEO pages carry no new English prose (r1582) | ready | — | 4942-4952 | — |
| 148 | product: the account the sheet never sells reaches the CEO page | ready | — | 4450-4497 | — |
| 149 | product: the battle report carries the book it is about | ready | — | 14731-14781 | — |
| 150 | product: the block band is rebuilt before the card embeds it | ready | — | 7364-7391 | — |
| 151 | product: the block family is complete, not merely self-consistent | ready | — | 5105-5123 | — |
| 152 | product: the book a person holds is priced in money (r1900) | ready | — | 1847-1883 | — |
| 153 | product: the book envelope says whose book it describes | ready | — | 4418-4443 | — |
| 154 | product: the book's CAGR is split into overnight / intraday / quiet / toll and the split closes to the same total | ready | — | 11500-11536 | — |
| 155 | product: the book's headline is priced one bar in the future, and the gap is measured | ready | — | 12170-12207 | — |
| 156 | product: the calendar split is re-read at matched candidate width, as a distribution rather than a point | ready | — | 7474-7502 | — |
| 157 | product: the capital face prices both roll masks and the page prints both (r1695) | ready | — | 2261-2279 | — |
| 158 | product: the card says which book its own width is not | ready | — | 6861-7109 | — |
| 159 | product: the card says which research questions its numbers already answered | ready | — | 4674-4744 | — |
| 160 | product: the card states which of its two arms the desk can trade | ready | — | 4674-4744 | — |
| 161 | product: the card table prices both arms in the headline rows | ready | — | 4674-4744 | — |
| 162 | product: the card's title names the bar its legs come from | ready | — | 6861-7109 | — |
| 163 | product: the carry split reproduces the ticket and stays ordered | ready | — | 10585-10662 | — |
| 164 | product: the cheapest book a person can hold is on the CEO page (r2173) | ready | — | 1366-1415 | — |
| 165 | product: the compute audit reads the claim face, not just the pool row | ready | — | 14977-15016 | — |
| 166 | product: the dashboard says which bar the three papers were priced on | ready | — | 11378-11408 | — |
| 167 | product: the day-of-month face counts sessions, not name-days | ready | — | 9824-9867 | — |
| 168 | product: the desk sheet refuses a gap instead of printing zero (r1701) | ready | — | 2450-2482 | — |
| 169 | product: the executable ticket decomposes its own headline | ready | — | 10668-10751 | — |
| 170 | product: the execution-claim face runs on the card it reads, not ahead of it | ready | — | 9003-9017 | — |
| 171 | product: the expectation table's rows name the ruler that priced each one | ready | — | 13586-13638 | — |
| 172 | product: the fill is sliced over k opens and priced against the declared arm | ready | — | 12310-12363 | — |
| 173 | product: the flip damper is adopted or rejected by path cells, not one run | ready | — | 9705-9756 | — |
| 174 | product: the forward ledger publishes its own noise floor | ready | — | 5509-5520 | — |
| 175 | product: the human faces quote the measured draw-tail share, not the impression | ready | — | 5228-5259 | — |
| 176 | product: the idle-cash money reaches the CEO page, same numbers | ready | — | 4825-4847 | — |
| 177 | product: the index-futures page carries the capital face's numbers (r1688) | ready | — | 2228-2235 | — |
| 178 | product: the ladder advice on the ticket carries the price measured since | ready | — | 10758-10798 | — |
| 179 | product: the lane-silence face names whether the lane is switched off | ready | — | 15021-15051 | — |
| 180 | product: the live book's net month rides the chain as a check/run pair | ready | — | 7154-7167 | — |
| 181 | product: the live quote is priced before the page that prints it | ready | — | 7306-7313 | — |
| 182 | product: the live-quote section and the panel's own lane agree on tonight | ready | — | 10463-10510 | — |
| 183 | product: the live-width gate tells a re-issued ticket from a hand edit | ready | — | 4999-5035 | — |
| 184 | product: the matched-width control is laddered across book widths, with the invariance of the gap published beside it | ready | — | 7503-7534 | — |
| 185 | product: the mid-month gap arrives split into timing and selection | ready | — | 7446-7473 | — |
| 186 | product: the missing bar is not a fill an operator could have chosen | ready | — | 13732-13785 | — |
| 187 | product: the next sheet starts from the account as it stands, not its last trade | ready | — | 4504-4533 | — |
| 188 | product: the observation-rate ladder prices its own resolution | ready | — | 9868-10039 | — |
| 189 | product: the off-book era leg is on the chain and publishes a cross-era verdict | ready | — | 7421-7445 | — |
| 190 | product: the one-bar price is not recoverable by smoothing the causal score | ready | — | 12215-12256 | — |
| 191 | product: the operator page prices the basket the ticket actually holds | ready | — | 12696-12777 | — |
| 192 | product: the operator page prices the cash half on the sheet's own three rates | ready | — | 13075-13249 | — |
| 193 | product: the operator page prints how long the wait is | ready | — | 12420-12466 | — |
| 194 | product: the operator page says how much money this book needs | ready | — | 12614-12689 | — |
| 195 | product: the operator page says the entry gate sets capacity, not return | ready | — | 13476-13578 | — |
| 196 | product: the operator page says whether this book was runnable in 2020 | ready | — | 12539-12606 | — |
| 197 | product: the operator page says which window its numbers came from | ready | — | 12473-12533 | — |
| 198 | product: the order sheet carries the permission it must obey | ready | — | 7739-7767 | — |
| 199 | product: the order sheet prices money itself (1M/3M/10M/30M) | ready | — | 11327-11371 | — |
| 200 | product: the order sheet prices the bar it says it is priced on | ready | — | 7811-7846 | — |
| 201 | product: the order sheet prices the cash half in CNY at today's rate | ready | — | 13005-13068 | — |
| 202 | product: the order sheet prints the floor's per-name cut, not only its total | ready | — | 7772-7805 | — |
| 203 | product: the order sheet states whether the book may take new capital | ready | — | 7852-7884 | — |
| 204 | product: the order ticket discloses how many bets the sleeve holds | ready | — | 7709-7735 | — |
| 205 | product: the overnight gap is priced as the last channel between decide and fill | ready | — | 12262-12302 | — |
| 206 | product: the page answers whether the commodity sleeve needs its own gate | ready | — | 11601-11702 | — |
| 207 | product: the page names which half refused the carry product (r1910) | ready | — | 14436-14471 | — |
| 208 | product: the page never says 'nothing to do today' on the day it names as the rebalance | ready | — | 6861-7109 | — |
| 209 | product: the page prices its break-even at the rate the ticket pays | ready | — | 12785-12855 | — |
| 210 | product: the page prices the cost assumption under every number | ready | — | 13918-13975 | — |
| 211 | product: the page says how many names the lot grid actually holds | ready | — | 12927-12997 | — |
| 212 | product: the page says what fills at the open and whose book that is | ready | — | 5583-5589 | — |
| 213 | product: the page says whose CAGR it is quoting (top-3 share and both deletions) | ready | — | 11543-11592 | — |
| 214 | product: the page shows the book's own luck distribution, not just a point | ready | — | 4586-4619 | — |
| 215 | product: the page tells a de-levered book from a well-timed one | ready | — | 13792-13871 | — |
| 216 | product: the page's own pricing day is read through one reader | ready | — | 13877-13910 | — |
| 217 | product: the paper book owns the book the card sells | ready | — | 5541-5571 | — |
| 218 | product: the paper puts today-words on the page's own day | ready | — | 5592-5597 | — |
| 219 | product: the percentile face is rebuilt before the ticket embeds it | ready | — | 7364-7391 | — |
| 220 | product: the premium face is re-derived before it is judged | ready | — | 7364-7391 | — |
| 221 | product: the premium-regime split may not be called separable, and its rule must beat its own exposure (r2185) | ready | — | 1635-1714 | — |
| 222 | product: the price of waiting reaches the sheet that trades | ready | — | 4891-4912 | — |
| 223 | product: the printed cap is reconciled with the priced book on both faces | ready | — | 14149-14210 | — |
| 224 | product: the prior-signs page names the arm peeking picks and its OOS number | ready | — | 5374-5401 | — |
| 225 | product: the promised fill and the fill receipt are both recomputable | ready | — | 5574-5580 | — |
| 226 | product: the reform direction audit cannot report a clean readout over a losing admission | ready | — | 14296-14308 | — |
| 227 | product: the regime cap is compared with the money actually deployed | ready | — | 4782-4808 | — |
| 228 | product: the row the 11-08 enable decision reads agrees with the declaration | ready | — | 6538-6613 | — |
| 229 | product: the row the operator reads has a full-window number in its full window column | ready | — | 13646-13724 | — |
| 230 | product: the seat face's cutoff is the bar it read | ready | — | 4918-4934 | — |
| 231 | product: the sheet a person holds says whether it is a missed run (r1890) | ready | — | 1163-1200 | — |
| 232 | product: the sheet issued from the card is that card's own book | ready | — | 5541-5571 | — |
| 233 | product: the sheet names the fill day it already knows | ready | — | 6861-7109 | — |
| 234 | product: the sheet prints what it pays and where that price sits in history | ready | — | 13258-13379 | — |
| 235 | product: the sheet says how far its k sits from the ruler that signed it, and the zone is re-derived from the numbers it prints | ready | — | 11414-11491 | — |
| 236 | product: the sheet's swap-section freshness is re-derived, not remembered | ready | — | 6861-7109 | — |
| 237 | product: the sheet's trigger section names which scope its threshold has | ready | — | 9027-9477 | — |
| 238 | product: the six seats' idle cash can be priced (selftest) | ready | — | 4814-4824 | — |
| 239 | product: the sleeve page says how much of today's label is membership (r2217) | ready | — | 1794-1841 | — |
| 240 | product: the sleeve-gate answer survives a moved decision grid | ready | — | 11711-11786 | — |
| 241 | product: the split's cushion band must match its verdict, and the cushioned mean must be the sleeve mix (r2185) | ready | — | 1719-1785 | — |
| 242 | product: the split's cushion is half the losing months, and it is arithmetic (r2181) | ready | — | 1567-1629 | — |
| 243 | product: the split's weight is asked back without hindsight (r2180) | ready | — | 1511-1561 | — |
| 244 | product: the state tilt prices the toll it would need | ready | — | 10514-10580 | — |
| 245 | product: the state tilt publishes its own effective sample size | ready | — | 10046-10106 | — |
| 246 | product: the substitution rulers reach the CEO page (r1933) | ready | — | 2710-2734 | — |
| 247 | product: the swap block prints the face's own build stamp | ready | — | 2689-2706 | — |
| 248 | product: the swap page states its verdict and the ETF share it costs | ready | — | 2674-2684 | — |
| 249 | product: the tenor verdict is on the page (r1931) | ready | — | 2408-2436 | — |
| 250 | product: the three papers print the day each was priced on, and can disagree | ready | — | 11212-11320 | — |
| 251 | product: the ticket prints which sizing road the book runs | ready | — | 2534-2543 | — |
| 252 | product: the ticket says what it costs to open and which line is executable | ready | — | 2569-2580 | — |
| 253 | product: the ticket's positions edge names a missed run, not a content mismatch | ready | — | 1112-1156 | — |
| 254 | product: the turn-of-month overlay keeps its rule, its toll and its OOS record | ready | — | 9868-10039 | — |
| 255 | product: the two adjudications on the sheet read the same panel | ready | — | 7852-7884 | — |
| 256 | product: the two live widths are priced on one ruler and the gap is inside the engines' own disagreement | ready | — | 14849-14924 | — |
| 257 | product: the veto list carries the share of the panel its day holds (r2380) | ready | — | 2887-2904 | — |
| 258 | product: the veto verdict only greens when it beats the random drop too (r1864c) | ready | — | 2865-2882 | — |
| 259 | product: the vol overlay's tail is priced on the same draw as its middle | ready | — | 5181-5223 | — |
| 260 | product: the vol window is judged on more than one decision calendar | ready | — | 12063-12105 | — |
| 261 | product: the volatility gate separates held days from episodes | ready | — | 9868-10039 | — |
| 262 | product: the voltail family is complete, not merely self-consistent | ready | — | 5128-5146 | — |
| 263 | product: the wait fee lands on the ticket's own size (r1913) | ready | — | 1306-1360 | — |
| 264 | product: the width family is re-derived before the page that quotes it | ready | — | 7318-7331 | — |
| 265 | product: the width ladder is split into timing and selection, so its movement is attributed to a named part | ready | — | 7535-7575 | — |
| 266 | product: the width ladder names why it cannot be quoted, and the buffer line is tested on a point it never saw | ready | — | 14782-14848 | — |
| 267 | product: the width sign is read against a noise score, not just another grid | ready | — | 14925-14976 | — |
| 268 | product: the width survival test measures every clock it judges | ready | — | 7336-7359 | — |
| 269 | product: the window grid's floor is the engine's, measured not assumed | ready | — | 12115-12164 | — |
| 270 | product: the worst 1% is published on the block arms | ready | — | 5072-5099 | — |
| 271 | product: three faces of one book price one panel, and the digest can move | ready | — | 11025-11106 | — |
| 272 | product: toll-ladder verdict is recomputable from the arm faces | ready | — | 8881-8936 | — |
| 273 | product: treasury curve verdict is re-derived from its own criteria (r1691) | ready | — | 2797-2846 | — |
| 274 | product: wallet years start together, and the last year says it is a slice (r2175) | ready | — | 1420-1451 | — |
| 275 | rules: T+0 list | ready | — | 1928-1929 | — |
| 276 | suite: a repeated selftest rides the first judgement (r1602) | ready | — | 2908-2909 | — |
| 277 | suite: a selftest started early is already answered when its leg arrives (r1603) | ready | — | 2912-2913 | — |
| 278 | tooling: every harness subprocess capture pins encoding and errors | ready | — | 4388-4413 | — |
| 279 | config: paths | ready | — | 1885-1889, 1890-1891 | — |
| 280 | product: ETF book legs wired into the S6 chain | ready | — | 4745-4765, 8980-9002 | — |
| 281 | product: ETF live-book page current and its money closes | ready | — | 6861-7109, 9027-9477 | — |
| 282 | product: ETF live-book page says whether to trade today | ready | — | 6861-7109, 9027-9477 | — |
| 283 | product: ETF live-book stress rows are their own percentages x capital | ready | — | 6861-7109, 9027-9477 | — |
| 284 | product: ETF live-book yuan figures are its own percentages x its own capital | ready | — | 6861-7109, 9027-9477 | — |
| 285 | product: both reader faces print the cut that picks the universe, recomputed | ready | — | 6861-7109, 9027-9477 | — |
| 286 | config: param grid | one_hop | combos | 1893-1893 | — |
| 287 | data: core ETF pool | one_hop | core_files | 1900-1901 | — |
| 288 | engine: deterministic | chained | det_ok | 1955-1955 | — |
| 289 | engine: emptying cutoff refused (RW-2) | one_hop | raised | 1997-1998 | — |
| 290 | engine: legacy keyset intact without evidence_cutoff (RW-2) | chained | r1 | 1990-1991 | — |
| 291 | exit: P1 signal_reversal beats P2 stop (RW-7) | chained | _p12 | 2099-2101 | — |
| 292 | exit: P2 stop_loss beats P3 take_profit (RW-7) | chained | _p23 | 2105-2108 | — |
| 293 | exit: P4 time_decay beats P5 loss_time_stop (RW-7) | chained | _p45 | 2110-2112 | — |
| 294 | exit: P6 global_hard_limit terminal tier (RW-7) | chained | _p6 | 2114-2116 | — |
| 295 | exit: hard stop -8% | chained | a3 | 1939-1939 | — |
| 296 | exit: hold otherwise | chained | a4 | 1940-1940 | — |
| 297 | exit: loss 8d force-close | chained | a1 | 1936-1936 | — |
| 298 | exit: tiered take-profit | chained | a2 | 1937-1938 | — |
| 299 | fleet: a thin face reads as UNKNOWN, not as a calm row | one_hop | _tf | 7190-7212 | — |
| 300 | fleet: live machine-health rows carry every pinned field | one_hop | _mf | 7177-7189 | — |
| 301 | gate: rejections raise, never silently drop (RW-7) | one_hop | _rej | 2138-2142 | — |
| 302 | harness: the suite's own wall clock names its slow legs | one_hop | _saved_perf | 1012-1020 | — |
| 303 | network: detector | one_hop | nt | 2170-2170 | — |
| 304 | network: status readable | one_hop | st | 2172-2172 | — |
| 305 | network: traffic gate | one_hop | ok_small | 2174-2174 | — |
| 306 | panel gate: stale in-service member refused (RW-4) | chained | res_stale | 2042-2044 | — |
| 307 | panel gate: twins refused, len(set)==len(list) (RW-4) | chained | res_twin | 2038-2041 | — |
| 308 | product: ETF registry runs after every face it summarises | one_hop | _rg | 9018-9026 | — |
| 309 | product: ETF registry says when the staggered book turns | one_hop | _rg | 5598-5606 | — |
| 310 | product: a bar restated after settling reaches the ticket's own ledger line | one_hop | _stamp30 | 10823-10937 | — |
| 311 | product: a stale cohort is named, not counted | one_hop | _la | 5628-5643 | — |
| 312 | product: every candidate edge states the file it was read from | one_hop | _sig | 5521-5540 | — |
| 313 | product: the CEO page carries today's market risk tape | chained | v | 14049-14141 | — |
| 314 | product: the CEO page still prints where in the day the money is earned | one_hop | _pg31 | 10395-10457 | — |
| 315 | product: the adopted flip damper reaches the live shadow book | chained | m | 9757-9823 | — |
| 316 | product: the forward face prices what its horizon can resolve, not only bars | one_hop | _sig | 5521-5540 | — |
| 317 | product: the page itself names the sections that sit on an older bar | one_hop | _SB78 | 11851-11892 | — |
| 318 | product: the paired-rows family on disk is complete and stray-proof | one_hop | _tf | 5152-5175 | — |
| 319 | product: the price of waiting reaches the page the CEO opens (r1893) | chained | v | 1206-1300 | — |
| 320 | product: whose disk the lane numbers are on reaches both human faces | one_hop | _g2 | 6408-6462 | — |
| 321 | rules: fee schedule sane | chained | cost_rate | 1926-1927 | — |
| 322 | config: combo_hash deterministic | chained | h1, h2 | 1896-1896 | — |
| 323 | data: freshness | chained | latest, stale_days | 1921-1922 | — |
| 324 | engine: T+1 respected | chained | r1, same_day | 1958-1959 | — |
| 325 | engine: exits fill at T+1 open (RW-1) | chained | bad_exit_px, r1 | 1965-1966 | — |
| 326 | engine: grid legacy divergence = declared 0.041bp (RW-3) | chained | _gp, grid_delta | 2015-2018 | — |
| 327 | engine: single-source cost parity (RW-3) | chained | engine_side, parity_ok | 2012-2014 | — |
| 328 | gate: daily_loss_breaker boundary (RW-7) | one_hop | RISK, _g | 2118-2120 | — |
| 329 | gate: emit_order_sheet is the sole gated exit (RW-7) | chained | _emit_refused, _wrote | 2164-2166 | — |
| 330 | gate: halted day still lets exits through (RW-7) | chained | _gsell, _halt_sell | 2146-2148 | — |
| 331 | harness: a face rewritten mid-run is named as moved, not judged | one_hop | _saved_t0, _tf | 1025-1045 | — |
| 332 | panel gate: out-of-lock + silent-shrink refused (RW-4) | chained | res_lock, res_shrink | 2045-2048 | — |
| 333 | data: OHLCV readable | one_hop | bad, core_files, panels | 1917-1918 | — |
| 334 | engine: evidence_cutoff hard truncation (RW-2) | chained | cut_d, n_after, trunc_ok | 1979-1981 | — |
| 335 | engine: one-word bar buy dropped + sell deferred (CN-A, D-38) | chained | _fills, _idx, _owm | 2087-2092 | — |
| 336 | panel gate: real in-service panel inside frozen 48-lock (RW-4) | chained | _pg, panels, res_real | 2034-2037 | — |
| 337 | product: astock residual veto layer selftest (r1864c) | chained | _rv_m, _rv_out, _rv_sel | 2861-2864 | — |
| 338 | product: the sheet prints what the price did after a reading like today's | one_hop | _md99, _syms99, _tk99 | 13387-13468 | — |
| 339 | rules: stock fee routing sell 18.141bp / buy 13.141bp (D-39) | chained | _d_buy, _d_sell, _ok_route | 2062-2066 | — |
| 340 | engine: rows actually read <= cutoff (RW-2) | chained | cut_d, meta, n_read, r3, window | 1983-1989 | — |
| 341 | engine: smoke backtest | chained | eq_ok, keys_ok, m, syms, tr_ok | 1953-1954 | — |

## 逐腿要搬的名字

- **config: every NAV date is re-derived from that instrument's own price path**：无需搬动（ready）。
- **config: every cap face is on the chain with a check, in DAG order**：无需搬动（ready）。
- **config: every face that prints a premium can name its session**：无需搬动（ready）。
- **config: every leg on the ticket says which day its NAV is from**：无需搬动（ready）。
- **config: every published JSON face opens and holds no repeated key**：无需搬动（ready）。
- **config: no CEO-facing page prints one measurement twice**：无需搬动（ready）。
- **config: no card or digest carries a control character**：无需搬动（ready）。
- **config: no card or digest carries an eaten path prefix**：无需搬动（ready）。
- **config: no checked face was left without a writer leg**：无需搬动（ready）。
- **config: no premium is priced in CNY against another session's NAV**：无需搬动（ready）。
- **config: no tracked blob carries a conflict-marker fragment**：无需搬动（ready）。
- **config: the cap-vs-book producer runs before the faces that quote it**：无需搬动（ready）。
- **config: the card ledger guard sees every card heading level**：无需搬动（ready）。
- **config: the staged JSON claw passes its own legs**：无需搬动（ready）。
- **env: core deps**：无需搬动（ready）。
- **fleet: GPU face leg wired into the S6 chain**：无需搬动（ready）。
- **fleet: GPU face self-consistent on heartbeat**：无需搬动（ready）。
- **fleet: a hostage lane nobody can pick up is named as a decision**：无需搬动（ready）。
- **fleet: a killed child is told apart from a child that said no**：无需搬动（ready）。
- **fleet: a lane green inside its own window says so on every face**：无需搬动（ready）。
- **fleet: a lane that appended nothing still says whether it reaches the last session**：无需搬动（ready）。
- **fleet: a lane that declares its stand-in is not uncertified**：无需搬动（ready）。
- **fleet: a lane that names its collector is not told nothing can be done**：无需搬动（ready）。
- **fleet: a lane whose clock is the statute is judged on the statute**：无需搬动（ready）。
- **fleet: a lane whose clock is the statute reaches the page**：无需搬动（ready）。
- **fleet: a panel newer than its envelope is not a stall**：无需搬动（ready）。
- **fleet: a panel tail read by sample is certified against a full scan**：无需搬动（ready）。
- **fleet: a partial-index commit cannot silently shrink the tree**：无需搬动（ready）。
- **fleet: a stand-in declared in the old shape is named, not trusted**：无需搬动（ready）。
- **fleet: bm-a's chain runner is the shared leg list, not a snapshot**：无需搬动（ready）。
- **fleet: health writer runs before the panel that reads it**：无需搬动（ready）。
- **fleet: heartbeat epoch fields present**：无需搬动（ready）。
- **fleet: machine-health face is machine-keyed, not a nesting generator**：无需搬动（ready）。
- **fleet: machine-health gate leg wired into the S6 chain**：无需搬动（ready）。
- **fleet: oversight writer's deployed copy tracks its source**：无需搬动（ready）。
- **fleet: panel carries the machine-health verdict, not a row count**：无需搬动（ready）。
- **fleet: the board page carries the full scan's holder count**：无需搬动（ready）。
- **fleet: the tree-shrink push gate is installed in both repos**：无需搬动（ready）。
- **fleet: this repo's last 20 commits lost no tree**：无需搬动（ready）。
- **harness: a page behind its ticket's quote session is named, never called a lie**：无需搬动（ready）。
- **harness: the funding leg forgives a trip stamp, never a real gap**：无需搬动（ready）。
- **harness: the risk-tape leg judges the panel's own day, not its newest one**：无需搬动（ready）。
- **memory: CODELY.md structure intact**：无需搬动（ready）。
- **meta: a page is certified against the one build it names, not across two**：无需搬动（ready）。
- **paper: pipeline selftest**：无需搬动（ready）。
- **pool: the deliverable reconciliation runs before anything counts pool ready**：无需搬动（ready）。
- **product: CPU work-hours are recomputable and every batch names a file**：无需搬动（ready）。
- **product: E196 carrier verdict is recomputable from its own gate**：无需搬动（ready）。
- **product: E198 cross-panel verdict is recomputable from its own gate**：无需搬动（ready）。
- **product: E199 detection floor is recomputable from its own gate**：无需搬动（ready）。
- **product: E222 sign-PIT verdict is recomputable from its own gate**：无需搬动（ready）。
- **product: E223 sign-enum verdict is recomputable from its own arm table**：无需搬动（ready）。
- **product: E224 sign-ordering transfer is recomputable from the per-period table**：无需搬动（ready）。
- **product: E227 sign ordering across cells is recomputable from the per-cell arm tables**：无需搬动（ready）。
- **product: E229 the quotable subset is priced against the full vector**：无需搬动（ready）。
- **product: E236 the sign-vector re-selection procedure is priced**：无需搬动（ready）。
- **product: E246 drawdown band reaches both trading pages**：无需搬动（ready）。
- **product: E271 the width ruler reaches both order documents**：无需搬动（ready）。
- **product: E272 each sheet says what its pairing could have detected**：无需搬动（ready）。
- **product: E298 concentration face re-derives its own verdict, and its sleeve arm really carries the top names**：无需搬动（ready）。
- **product: ETF book registry published**：无需搬动（ready）。
- **product: ETF live-book cash leg is priced off the repo panel's own close**：无需搬动（ready）。
- **product: ETF live-book page says how many independent bets the holdings are**：无需搬动（ready）。
- **product: a book face cannot be green on a panel it no longer measures**：无需搬动（ready）。
- **product: a copy that lags its own lane reaches the page, the board line and the printed run**：无需搬动（ready）。
- **product: a de-levered book is told apart from a well-timed one**：无需搬动（ready）。
- **product: a declared starting book is named as a declaration on both faces**：无需搬动（ready）。
- **product: a fixed fraction is only an adoption if it survives out of sample**：无需搬动（ready）。
- **product: a lane green inside its own window says how much slack is left on the board, not only on the board's markdown**：无需搬动（ready）。
- **product: a lane takeover declares whose disk holds the rows**：无需搬动（ready）。
- **product: a page section on an older bar is a note off the writer, a red on it**：无需搬动（ready）。
- **product: a restated forward bar says how far the chain moved**：无需搬动（ready）。
- **product: a rewritten mark keeps the value it replaced**：无需搬动（ready）。
- **product: a stale swap leg says who can move it, and a leg with its own producer is not told to wait for a file**：无需搬动（ready）。
- **product: a survival verdict stands on a reproduced shared cell**：无需搬动（ready）。
- **product: astock panel states its coverage, not just its date**：无需搬动（ready）。
- **product: both priced blocks name the roll mask they were measured under (r1694)**：无需搬动（ready）。
- **product: both reader faces state which price panel their numbers sit on**：无需搬动（ready）。
- **product: card amount column is executable money**：无需搬动（ready）。
- **product: card reconciles its two 2015-2019 readings**：无需搬动（ready）。
- **product: carry always-on price (selftest)**：无需搬动（ready）。
- **product: carry capacity lots (selftest)**：无需搬动（ready）。
- **product: carry capacity lots (size re-derived from today's panel)**：无需搬动（ready）。
- **product: carry decision face (selftest)**：无需搬动（ready）。
- **product: carry decision face (the five ranges add up to one answer)**：无需搬动（ready）。
- **product: carry roll-step reversal (is the roll-day step paid later)**：无需搬动（ready）。
- **product: carry roll-step reversal (selftest)**：无需搬动（ready）。
- **product: carry sleeve funding line (every number re-derived)**：无需搬动（ready）。
- **product: carry sleeve funding line (selftest)**：无需搬动（ready）。
- **product: carry sleeve integer ladder (every cell re-derived)**：无需搬动（ready）。
- **product: carry sleeve integer ladder (selftest)**：无需搬动（ready）。
- **product: carry sleeve margin arm (selftest)**：无需搬动（ready）。
- **product: carry sleeve sizing ruler (every consequence re-derived)**：无需搬动（ready）。
- **product: carry sleeve sizing ruler adopted (selftest)**：无需搬动（ready）。
- **product: carry-vs-ETF swap rulers (face re-derived from its inputs)**：无需搬动（ready）。
- **product: carry-vs-ETF swap rulers (selftest)**：无需搬动（ready）。
- **product: cash placement is reconciled against the book, and an unread account is not a zero gap**：无需搬动（ready）。
- **product: cash-leg ladder verdict is the panels' own rolls, not a typed-in answer**：无需搬动（ready）。
- **product: closed-axes face refuses a missing axis (selftest 19 legs)**：无需搬动（ready）。
- **product: closed-axes verdict re-derived from the four faces it quotes**：无需搬动（ready）。
- **product: dashboard carries the marks coverage gap**：无需搬动（ready）。
- **product: data lag audit face published**：无需搬动（ready）。
- **product: data lane freshness board agrees with the lanes and the calendar**：无需搬动（ready）。
- **product: every face a reader holds says whether the width's family was one world**：无需搬动（ready）。
- **product: every index panel reaches the futures panel's last bar**：无需搬动（ready）。
- **product: every lane names one host before any task is re-enabled**：无需搬动（ready）。
- **product: every marks hole carries a cause from the lane's own ownership contract**：无需搬动（ready）。
- **product: flip-rate arms cut flips, not exposure, and the cut is priced**：无需搬动（ready）。
- **product: futures TSMOM face is current, capped and not an order**：无需搬动（ready）。
- **product: futures TSMOM shadow face keeps its sizing rules**：无需搬动（ready）。
- **product: futures contract panel has a producer (selftest 8 legs)**：无需搬动（ready）。
- **product: futures contract refresh re-derived from the panel**：无需搬动（ready）。
- **product: futures overlay sweep keeps its blend arithmetic**：无需搬动（ready）。
- **product: how long a holder waits under water, re-derived from the published rows**：无需搬动（ready）。
- **product: index daily panel has a producer (selftest)**：无需搬动（ready）。
- **product: index-futures carry desk sheet (selftest)**：无需搬动（ready）。
- **product: index-futures proxy noise (selftest 21 legs)**：无需搬动（ready）。
- **product: index-futures proxy noise re-derived**：无需搬动（ready）。
- **product: index-futures roll cost measured (selftest 24 legs)**：无需搬动（ready）。
- **product: index-futures roll gaps (selftest 17 legs)**：无需搬动（ready）。
- **product: index-futures roll-gap states re-derived**：无需搬动（ready）。
- **product: live paper book states its price lag**：无需搬动（ready）。
- **product: marks coverage face names its holes**：无需搬动（ready）。
- **product: moving money between the books is priced, and a tie is not a gain (r2176)**：无需搬动（ready）。
- **product: one lot is priced beside the fee floor, and the page prints it**：无需搬动（ready）。
- **product: open-fill gate names its evidence tier and the bar tier's prices are the bars'**：无需搬动（ready）。
- **product: overlay breakeven is recomputable from its own ladder**：无需搬动（ready）。
- **product: overlay no-trade band is priced on both sides of the trade**：无需搬动（ready）。
- **product: overlay sweep sells risk and publishes the equal-risk reading**：无需搬动（ready）。
- **product: prior-signs face re-derives its verdict and the prior key is the textbook key**：无需搬动（ready）。
- **product: roll cost does not claim a verdict it cannot have (r1698)**：无需搬动（ready）。
- **product: roll tenor prices both policies (selftest 27 legs)**：无需搬动（ready）。
- **product: roll tenor re-derives from the contract panel**：无需搬动（ready）。
- **product: shock face prices its shocks off its own beta and ticket**：无需搬动（ready）。
- **product: staggered book states when each sleeve next turns**：无需搬动（ready）。
- **product: the CEO page carries today's actions, not only the full build**：无需搬动（ready）。
- **product: the CEO page prices the book's idle cash (r1908)**：无需搬动（ready）。
- **product: the CEO page prices the carry book's zero (funding line)**：无需搬动（ready）。
- **product: the CEO page prices the cash the sheet leaves behind**：无需搬动（ready）。
- **product: the CEO page prices the whole book in one line**：无需搬动（ready）。
- **product: the CEO page prints what following the book means tomorrow (lots + cash)**：无需搬动（ready）。
- **product: the CEO page says what part of the build order is premium**：无需搬动（ready）。
- **product: the CEO page shows where the six signs came from and what peeking pays**：无需搬动（ready）。
- **product: the CEO page's sections each name the bar they were priced on**：无需搬动（ready）。
- **product: the CEO-page quote audit runs after the pages it audits**：无需搬动（ready）。
- **product: the CEO-page quote gate runs after the sweep and owns a baseline**：无需搬动（ready）。
- **product: the Chinese CEO pages carry no new English prose (r1582)**：无需搬动（ready）。
- **product: the account the sheet never sells reaches the CEO page**：无需搬动（ready）。
- **product: the battle report carries the book it is about**：无需搬动（ready）。
- **product: the block band is rebuilt before the card embeds it**：无需搬动（ready）。
- **product: the block family is complete, not merely self-consistent**：无需搬动（ready）。
- **product: the book a person holds is priced in money (r1900)**：无需搬动（ready）。
- **product: the book envelope says whose book it describes**：无需搬动（ready）。
- **product: the book's CAGR is split into overnight / intraday / quiet / toll and the split closes to the same total**：无需搬动（ready）。
- **product: the book's headline is priced one bar in the future, and the gap is measured**：无需搬动（ready）。
- **product: the calendar split is re-read at matched candidate width, as a distribution rather than a point**：无需搬动（ready）。
- **product: the capital face prices both roll masks and the page prints both (r1695)**：无需搬动（ready）。
- **product: the card says which book its own width is not**：无需搬动（ready）。
- **product: the card says which research questions its numbers already answered**：无需搬动（ready）。
- **product: the card states which of its two arms the desk can trade**：无需搬动（ready）。
- **product: the card table prices both arms in the headline rows**：无需搬动（ready）。
- **product: the card's title names the bar its legs come from**：无需搬动（ready）。
- **product: the carry split reproduces the ticket and stays ordered**：无需搬动（ready）。
- **product: the cheapest book a person can hold is on the CEO page (r2173)**：无需搬动（ready）。
- **product: the compute audit reads the claim face, not just the pool row**：无需搬动（ready）。
- **product: the dashboard says which bar the three papers were priced on**：无需搬动（ready）。
- **product: the day-of-month face counts sessions, not name-days**：无需搬动（ready）。
- **product: the desk sheet refuses a gap instead of printing zero (r1701)**：无需搬动（ready）。
- **product: the executable ticket decomposes its own headline**：无需搬动（ready）。
- **product: the execution-claim face runs on the card it reads, not ahead of it**：无需搬动（ready）。
- **product: the expectation table's rows name the ruler that priced each one**：无需搬动（ready）。
- **product: the fill is sliced over k opens and priced against the declared arm**：无需搬动（ready）。
- **product: the flip damper is adopted or rejected by path cells, not one run**：无需搬动（ready）。
- **product: the forward ledger publishes its own noise floor**：无需搬动（ready）。
- **product: the human faces quote the measured draw-tail share, not the impression**：无需搬动（ready）。
- **product: the idle-cash money reaches the CEO page, same numbers**：无需搬动（ready）。
- **product: the index-futures page carries the capital face's numbers (r1688)**：无需搬动（ready）。
- **product: the ladder advice on the ticket carries the price measured since**：无需搬动（ready）。
- **product: the lane-silence face names whether the lane is switched off**：无需搬动（ready）。
- **product: the live book's net month rides the chain as a check/run pair**：无需搬动（ready）。
- **product: the live quote is priced before the page that prints it**：无需搬动（ready）。
- **product: the live-quote section and the panel's own lane agree on tonight**：无需搬动（ready）。
- **product: the live-width gate tells a re-issued ticket from a hand edit**：无需搬动（ready）。
- **product: the matched-width control is laddered across book widths, with the invariance of the gap published beside it**：无需搬动（ready）。
- **product: the mid-month gap arrives split into timing and selection**：无需搬动（ready）。
- **product: the missing bar is not a fill an operator could have chosen**：无需搬动（ready）。
- **product: the next sheet starts from the account as it stands, not its last trade**：无需搬动（ready）。
- **product: the observation-rate ladder prices its own resolution**：无需搬动（ready）。
- **product: the off-book era leg is on the chain and publishes a cross-era verdict**：无需搬动（ready）。
- **product: the one-bar price is not recoverable by smoothing the causal score**：无需搬动（ready）。
- **product: the operator page prices the basket the ticket actually holds**：无需搬动（ready）。
- **product: the operator page prices the cash half on the sheet's own three rates**：无需搬动（ready）。
- **product: the operator page prints how long the wait is**：无需搬动（ready）。
- **product: the operator page says how much money this book needs**：无需搬动（ready）。
- **product: the operator page says the entry gate sets capacity, not return**：无需搬动（ready）。
- **product: the operator page says whether this book was runnable in 2020**：无需搬动（ready）。
- **product: the operator page says which window its numbers came from**：无需搬动（ready）。
- **product: the order sheet carries the permission it must obey**：无需搬动（ready）。
- **product: the order sheet prices money itself (1M/3M/10M/30M)**：无需搬动（ready）。
- **product: the order sheet prices the bar it says it is priced on**：无需搬动（ready）。
- **product: the order sheet prices the cash half in CNY at today's rate**：无需搬动（ready）。
- **product: the order sheet prints the floor's per-name cut, not only its total**：无需搬动（ready）。
- **product: the order sheet states whether the book may take new capital**：无需搬动（ready）。
- **product: the order ticket discloses how many bets the sleeve holds**：无需搬动（ready）。
- **product: the overnight gap is priced as the last channel between decide and fill**：无需搬动（ready）。
- **product: the page answers whether the commodity sleeve needs its own gate**：无需搬动（ready）。
- **product: the page names which half refused the carry product (r1910)**：无需搬动（ready）。
- **product: the page never says 'nothing to do today' on the day it names as the rebalance**：无需搬动（ready）。
- **product: the page prices its break-even at the rate the ticket pays**：无需搬动（ready）。
- **product: the page prices the cost assumption under every number**：无需搬动（ready）。
- **product: the page says how many names the lot grid actually holds**：无需搬动（ready）。
- **product: the page says what fills at the open and whose book that is**：无需搬动（ready）。
- **product: the page says whose CAGR it is quoting (top-3 share and both deletions)**：无需搬动（ready）。
- **product: the page shows the book's own luck distribution, not just a point**：无需搬动（ready）。
- **product: the page tells a de-levered book from a well-timed one**：无需搬动（ready）。
- **product: the page's own pricing day is read through one reader**：无需搬动（ready）。
- **product: the paper book owns the book the card sells**：无需搬动（ready）。
- **product: the paper puts today-words on the page's own day**：无需搬动（ready）。
- **product: the percentile face is rebuilt before the ticket embeds it**：无需搬动（ready）。
- **product: the premium face is re-derived before it is judged**：无需搬动（ready）。
- **product: the premium-regime split may not be called separable, and its rule must beat its own exposure (r2185)**：无需搬动（ready）。
- **product: the price of waiting reaches the sheet that trades**：无需搬动（ready）。
- **product: the printed cap is reconciled with the priced book on both faces**：无需搬动（ready）。
- **product: the prior-signs page names the arm peeking picks and its OOS number**：无需搬动（ready）。
- **product: the promised fill and the fill receipt are both recomputable**：无需搬动（ready）。
- **product: the reform direction audit cannot report a clean readout over a losing admission**：无需搬动（ready）。
- **product: the regime cap is compared with the money actually deployed**：无需搬动（ready）。
- **product: the row the 11-08 enable decision reads agrees with the declaration**：无需搬动（ready）。
- **product: the row the operator reads has a full-window number in its full window column**：无需搬动（ready）。
- **product: the seat face's cutoff is the bar it read**：无需搬动（ready）。
- **product: the sheet a person holds says whether it is a missed run (r1890)**：无需搬动（ready）。
- **product: the sheet issued from the card is that card's own book**：无需搬动（ready）。
- **product: the sheet names the fill day it already knows**：无需搬动（ready）。
- **product: the sheet prints what it pays and where that price sits in history**：无需搬动（ready）。
- **product: the sheet says how far its k sits from the ruler that signed it, and the zone is re-derived from the numbers it prints**：无需搬动（ready）。
- **product: the sheet's swap-section freshness is re-derived, not remembered**：无需搬动（ready）。
- **product: the sheet's trigger section names which scope its threshold has**：无需搬动（ready）。
- **product: the six seats' idle cash can be priced (selftest)**：无需搬动（ready）。
- **product: the sleeve page says how much of today's label is membership (r2217)**：无需搬动（ready）。
- **product: the sleeve-gate answer survives a moved decision grid**：无需搬动（ready）。
- **product: the split's cushion band must match its verdict, and the cushioned mean must be the sleeve mix (r2185)**：无需搬动（ready）。
- **product: the split's cushion is half the losing months, and it is arithmetic (r2181)**：无需搬动（ready）。
- **product: the split's weight is asked back without hindsight (r2180)**：无需搬动（ready）。
- **product: the state tilt prices the toll it would need**：无需搬动（ready）。
- **product: the state tilt publishes its own effective sample size**：无需搬动（ready）。
- **product: the substitution rulers reach the CEO page (r1933)**：无需搬动（ready）。
- **product: the swap block prints the face's own build stamp**：无需搬动（ready）。
- **product: the swap page states its verdict and the ETF share it costs**：无需搬动（ready）。
- **product: the tenor verdict is on the page (r1931)**：无需搬动（ready）。
- **product: the three papers print the day each was priced on, and can disagree**：无需搬动（ready）。
- **product: the ticket prints which sizing road the book runs**：无需搬动（ready）。
- **product: the ticket says what it costs to open and which line is executable**：无需搬动（ready）。
- **product: the ticket's positions edge names a missed run, not a content mismatch**：无需搬动（ready）。
- **product: the turn-of-month overlay keeps its rule, its toll and its OOS record**：无需搬动（ready）。
- **product: the two adjudications on the sheet read the same panel**：无需搬动（ready）。
- **product: the two live widths are priced on one ruler and the gap is inside the engines' own disagreement**：无需搬动（ready）。
- **product: the veto list carries the share of the panel its day holds (r2380)**：无需搬动（ready）。
- **product: the veto verdict only greens when it beats the random drop too (r1864c)**：无需搬动（ready）。
- **product: the vol overlay's tail is priced on the same draw as its middle**：无需搬动（ready）。
- **product: the vol window is judged on more than one decision calendar**：无需搬动（ready）。
- **product: the volatility gate separates held days from episodes**：无需搬动（ready）。
- **product: the voltail family is complete, not merely self-consistent**：无需搬动（ready）。
- **product: the wait fee lands on the ticket's own size (r1913)**：无需搬动（ready）。
- **product: the width family is re-derived before the page that quotes it**：无需搬动（ready）。
- **product: the width ladder is split into timing and selection, so its movement is attributed to a named part**：无需搬动（ready）。
- **product: the width ladder names why it cannot be quoted, and the buffer line is tested on a point it never saw**：无需搬动（ready）。
- **product: the width sign is read against a noise score, not just another grid**：无需搬动（ready）。
- **product: the width survival test measures every clock it judges**：无需搬动（ready）。
- **product: the window grid's floor is the engine's, measured not assumed**：无需搬动（ready）。
- **product: the worst 1% is published on the block arms**：无需搬动（ready）。
- **product: three faces of one book price one panel, and the digest can move**：无需搬动（ready）。
- **product: toll-ladder verdict is recomputable from the arm faces**：无需搬动（ready）。
- **product: treasury curve verdict is re-derived from its own criteria (r1691)**：无需搬动（ready）。
- **product: wallet years start together, and the last year says it is a slice (r2175)**：无需搬动（ready）。
- **rules: T+0 list**：无需搬动（ready）。
- **suite: a repeated selftest rides the first judgement (r1602)**：无需搬动（ready）。
- **suite: a selftest started early is already answered when its leg arrives (r1603)**：无需搬动（ready）。
- **tooling: every harness subprocess capture pins encoding and errors**：无需搬动（ready）。
- **config: paths**：无需搬动（ready）。
- **product: ETF book legs wired into the S6 chain**：无需搬动（ready）。
- **product: ETF live-book page current and its money closes**：无需搬动（ready）。
- **product: ETF live-book page says whether to trade today**：无需搬动（ready）。
- **product: ETF live-book stress rows are their own percentages x capital**：无需搬动（ready）。
- **product: ETF live-book yuan figures are its own percentages x its own capital**：无需搬动（ready）。
- **product: both reader faces print the cut that picks the universe, recomputed**：无需搬动（ready）。
- **config: param grid**（one_hop）
  - `combos` ← 第 28 条语句（行 1892-1892）
  - 未归因名字：`len`
- **data: core ETF pool**（one_hop）
  - `core_files` ← 第 36 条语句（行 1898-1899）
  - 未归因名字：`len`
- **engine: deterministic**（chained）
  - `det_ok` ← 第 71 条语句（行 1951-1952）·它自己还读：`r1`, `r2`
- **engine: emptying cutoff refused (RW-2)**（one_hop）
  - `raised` ← 第 91 条语句（行 1992-1992）
- **engine: legacy keyset intact without evidence_cutoff (RW-2)**（chained）
  - `r1` ← 第 65 条语句（行 1944-1944）·它自己还读：`window`
- **exit: P1 signal_reversal beats P2 stop (RW-7)**（chained）
  - `_p12` ← 第 142 条语句（行 2097-2098）·它自己还读：`cfg`
- **exit: P2 stop_loss beats P3 take_profit (RW-7)**（chained）
  - `_p23` ← 第 144 条语句（行 2102-2104）·它自己还读：`cfg`
  - 未归因名字：`abs`
- **exit: P4 time_decay beats P5 loss_time_stop (RW-7)**（chained）
  - `_p45` ← 第 146 条语句（行 2109-2109）·它自己还读：`cfg`
- **exit: P6 global_hard_limit terminal tier (RW-7)**（chained）
  - `_p6` ← 第 148 条语句（行 2113-2113）·它自己还读：`cfg`
- **exit: hard stop -8%**（chained）
  - `a3` ← 第 56 条语句（行 1934-1934）·它自己还读：`cfg`
- **exit: hold otherwise**（chained）
  - `a4` ← 第 57 条语句（行 1935-1935）·它自己还读：`cfg`
- **exit: loss 8d force-close**（chained）
  - `a1` ← 第 54 条语句（行 1932-1932）·它自己还读：`cfg`
- **exit: tiered take-profit**（chained）
  - `a2` ← 第 55 条语句（行 1933-1933）·它自己还读：`cfg`
  - 未归因名字：`abs`
- **fleet: a thin face reads as UNKNOWN, not as a calm row**（one_hop）
  - `_tf` ← 第 189 条语句（行 2408-2436）
  - 未归因名字：`Exception`, `open`, `str`
- **fleet: live machine-health rows carry every pinned field**（one_hop）
  - `_mf` ← 第 284 条语句（行 6105-6201）
  - 未归因名字：`Exception`, `bool`, `len`, `str`
- **gate: rejections raise, never silently drop (RW-7)**（one_hop）
  - `_rej` ← 第 153 条语句（行 2122-2122）
  - 未归因名字：`all`, `list`
- **harness: the suite's own wall clock names its slow legs**（one_hop）
  - `_saved_perf` ← 第 5 条语句（行 1011-1011）
- **network: detector**（one_hop）
  - `nt` ← 第 166 条语句（行 2169-2169）
- **network: status readable**（one_hop）
  - `st` ← 第 168 条语句（行 2171-2171）
  - 未归因名字：`dict`, `isinstance`
- **network: traffic gate**（one_hop）
  - `ok_small` ← 第 170 条语句（行 2173-2173）
  - 未归因名字：`bool`, `isinstance`
- **panel gate: stale in-service member refused (RW-4)**（chained）
  - `res_stale` ← 第 112 条语句（行 2030-2031）·它自己还读：`_pg`, `stale_fx`
  - 未归因名字：`any`
- **panel gate: twins refused, len(set)==len(list) (RW-4)**（chained）
  - `res_twin` ← 第 110 条语句（行 2027-2027）·它自己还读：`_pg`, `syn`
  - 未归因名字：`any`
- **product: ETF registry runs after every face it summarises**（one_hop）
  - `_rg` ← 第 237 条语句（行 4766-4776）
  - 未归因名字：`Exception`, `str`
- **product: ETF registry says when the staggered book turns**（one_hop）
  - `_rg` ← 第 237 条语句（行 4766-4776）
  - 未归因名字：`Exception`, `all`, `len`, `str`
- **product: a bar restated after settling reaches the ticket's own ledger line**（one_hop）
  - `_stamp30` ← 第 369 条语句（行 10803-10814）
  - 未归因名字：`Exception`, `PATHS`, `dict`, `float`, `int`, `isinstance`, `len`, `list`
- **product: a stale cohort is named, not counted**（one_hop）
  - `_la` ← 第 271 条语句（行 5618-5627）
  - 未归因名字：`Exception`, `all`, `isinstance`, `len`, `list`, `min`, `str`
- **product: every candidate edge states the file it was read from**（one_hop）
  - `_sig` ← 第 263 条语句（行 5509-5520）
  - 未归因名字：`Exception`, `all`, `float`, `int`, `isinstance`, `len`, `sorted`, `str`
- **product: the CEO page carries today's market risk tape**（chained）
  - `v` ← 第 69 条语句（行 1949-1949）·它自己还读：`r1`
  - 未归因名字：`Exception`, `PATHS`, `int`, `max`, `open`, `repr`, `str`
- **product: the CEO page still prints where in the day the money is earned**（one_hop）
  - `_pg31` ← 第 395 条语句（行 12420-12466）
  - 未归因名字：`Exception`, `PATHS`, `_la31`, `_tf31`, `open`, `repr`, `sorted`
- **product: the adopted flip damper reaches the live shadow book**（chained）
  - `m` ← 第 67 条语句（行 1946-1946）·它自己还读：`r1`
  - 未归因名字：`Exception`, `_F`, `_P`, `_S`, `_json`, `float`, `int`, `open`
- **product: the forward face prices what its horizon can resolve, not only bars**（one_hop）
  - `_sig` ← 第 263 条语句（行 5509-5520）
  - 未归因名字：`Exception`, `all`, `float`, `int`, `isinstance`, `len`, `sorted`, `str`
- **product: the page itself names the sections that sit on an older bar**（one_hop）
  - `_SB78` ← 第 383 条语句（行 11793-11845）
  - 未归因名字：`Exception`, `__file__`, `open`, `repr`
- **product: the paired-rows family on disk is complete and stray-proof**（one_hop）
  - `_tf` ← 第 189 条语句（行 2408-2436）
  - 未归因名字：`Exception`, `_NE4`, `len`, `open`, `str`
- **product: the price of waiting reaches the page the CEO opens (r1893)**（chained）
  - `v` ← 第 69 条语句（行 1949-1949）·它自己还读：`r1`
  - 未归因名字：`Exception`, `float`, `len`, `max`, `open`, `repr`, `sorted`, `zip`
- **product: whose disk the lane numbers are on reaches both human faces**（one_hop）
  - `_g2` ← 第 256 条语句（行 5321-5338）
  - 未归因名字：`Exception`, `_dlf`, `bool`, `open`, `sorted`, `str`
- **rules: fee schedule sane**（chained）
  - `cost_rate` ← 第 49 条语句（行 1925-1925）·它自己还读：`fee`
- **config: combo_hash deterministic**（chained）
  - `h1` ← 第 30 条语句（行 1894-1894）·它自己还读：`combos`
  - `h2` ← 第 31 条语句（行 1894-1894）·它自己还读：`combos`
  - 未归因名字：`len`
- **data: freshness**（chained）
  - `latest` ← 第 44 条语句（行 1919-1919）·它自己还读：`latest_dates`
  - `stale_days` ← 第 45 条语句（行 1920-1920）·它自己还读：`latest`
- **engine: T+1 respected**（chained）
  - `r1` ← 第 65 条语句（行 1944-1944）·它自己还读：`window`
  - `same_day` ← 第 74 条语句（行 1956-1957）·它自己还读：`r1`
  - 未归因名字：`len`
- **engine: exits fill at T+1 open (RW-1)**（chained）
  - `bad_exit_px` ← 第 77 条语句（行 1962-1964）·它自己还读：`open_px`, `r1`
  - `r1` ← 第 65 条语句（行 1944-1944）·它自己还读：`window`
  - 未归因名字：`len`
- **engine: grid legacy divergence = declared 0.041bp (RW-3)**（chained）
  - `_gp` ← 第 327 条语句（行 7739-7767）
  - `grid_delta` ← 第 102 条语句（行 2010-2011）·它自己还读：`_gp`, `_lp`, `bar_notional`
  - 未归因名字：`abs`
- **engine: single-source cost parity (RW-3)**（chained）
  - `engine_side` ← 第 97 条语句（行 2002-2002）·它自己还读：`bar_notional`, `cost_rate`
  - `parity_ok` ← 第 101 条语句（行 2007-2009）·它自己还读：`_lp`, `active_faces`
  - 未归因名字：`cost_spec`
- **gate: daily_loss_breaker boundary (RW-7)**（one_hop）
  - `RISK` ← 第 140 条语句（行 2094-2094）
  - `_g` ← 第 150 条语句（行 2117-2117）
- **gate: emit_order_sheet is the sole gated exit (RW-7)**（chained）
  - `_emit_refused` ← 第 159 条语句（行 2149-2149）
  - `_wrote` ← 第 162 条语句（行 2155-2163）·它自己还读：`_ord_ok`, `_tf`
- **gate: halted day still lets exits through (RW-7)**（chained）
  - `_gsell` ← 第 157 条语句（行 2144-2145）·它自己还读：`_halt_sell`
  - `_halt_sell` ← 第 156 条语句（行 2143-2143）
- **harness: a face rewritten mid-run is named as moved, not judged**（one_hop）
  - `_saved_t0` ← 第 7 条语句（行 1024-1024）
  - `_tf` ← 第 189 条语句（行 2408-2436）
  - 未归因名字：`Exception`, `open`, `repr`
- **panel gate: out-of-lock + silent-shrink refused (RW-4)**（chained）
  - `res_lock` ← 第 113 条语句（行 2032-2032）·它自己还读：`_pg`, `syn`
  - `res_shrink` ← 第 114 条语句（行 2033-2033）·它自己还读：`_pg`, `syn`
  - 未归因名字：`any`
- **data: OHLCV readable**（one_hop）
  - `bad` ← 第 41 条语句（行 1906-1906）
  - `core_files` ← 第 36 条语句（行 1898-1899）
  - `panels` ← 第 39 条语句（行 1904-1904）
  - 未归因名字：`len`
- **engine: evidence_cutoff hard truncation (RW-2)**（chained）
  - `cut_d` ← 第 80 条语句（行 1968-1968）·它自己还读：`cut_i`, `window`
  - `n_after` ← 第 81 条语句（行 1969-1969）·它自己还读：`cut_d`, `window`
  - `trunc_ok` ← 第 86 条语句（行 1974-1978）·它自己还读：`cut_d`, `meta`, `n_after`, `r3`, `r4`
- **engine: one-word bar buy dropped + sell deferred (CN-A, D-38)**（chained）
  - `_fills` ← 第 137 条语句（行 2086-2086）·它自己还读：`_r`
  - `_idx` ← 第 128 条语句（行 2067-2067）
  - `_owm` ← 第 136 条语句（行 2085-2085）·它自己还读：`_r`
  - 未归因名字：`str`
- **panel gate: real in-service panel inside frozen 48-lock (RW-4)**（chained）
  - `_pg` ← 第 175 条语句（行 2242-2255）
  - `panels` ← 第 39 条语句（行 1904-1904）
  - `res_real` ← 第 108 条语句（行 2023-2023）·它自己还读：`_pg`, `inv_real`, `panels`
  - 未归因名字：`len`
- **product: astock residual veto layer selftest (r1864c)**（chained）
  - `_rv_m` ← 第 220 条语句（行 2860-2860）·它自己还读：`_rv_out`
  - `_rv_out` ← 第 219 条语句（行 2859-2859）·它自己还读：`_rv_sel`
  - `_rv_sel` ← 第 218 条语句（行 2852-2854）
  - 未归因名字：`bool`, `int`
- **product: the sheet prints what the price did after a reading like today's**（one_hop）
  - `_md99` ← 第 405 条语句（行 13258-13379）
  - `_syms99` ← 第 405 条语句（行 13258-13379）
  - `_tk99` ← 第 405 条语句（行 13258-13379）
  - 未归因名字：`Exception`, `PATHS`, `abs`, `dict`, `enumerate`, `float`, `isinstance`, `next`
- **rules: stock fee routing sell 18.141bp / buy 13.141bp (D-39)**（chained）
  - `_d_buy` ← 第 125 条语句（行 2060-2060）·它自己还读：`_b_e`, `_fs_stk`
  - `_d_sell` ← 第 126 条语句（行 2061-2061）·它自己还读：`_fs_stk`, `_s_e`
  - `_ok_route` ← 第 122 条语句（行 2052-2057）·它自己还读：`_fs_etf`, `_fs_stk`
  - 未归因名字：`abs`, `cost_spec`
- **engine: rows actually read <= cutoff (RW-2)**（chained）
  - `cut_d` ← 第 80 条语句（行 1968-1968）·它自己还读：`cut_i`, `window`
  - `meta` ← 第 85 条语句（行 1973-1973）·它自己还读：`r3`
  - `n_read` ← 第 88 条语句（行 1982-1982）·它自己还读：`cut_d`, `window`
  - `r3` ← 第 82 条语句（行 1970-1970）·它自己还读：`cut_d`, `window`
  - `window` ← 第 64 条语句（行 1943-1943）·它自己还读：`panels`, `syms`
  - 未归因名字：`bool`, `len`, `pd`, `sorted`, `str`
- **engine: smoke backtest**（chained）
  - `eq_ok` ← 第 69 条语句（行 1949-1949）·它自己还读：`r1`
  - `keys_ok` ← 第 68 条语句（行 1947-1948）·它自己还读：`m`
  - `m` ← 第 67 条语句（行 1946-1946）·它自己还读：`r1`
  - `syms` ← 第 63 条语句（行 1942-1942）·它自己还读：`panels`
  - `tr_ok` ← 第 70 条语句（行 1950-1950）·它自己还读：`r1`
  - 未归因名字：`len`

## 这张表不回答的事

- 它只认得**字面写出**的 `check("腿名", …)`：suite 运行时计数比本表多出的腿
  （循环里拼名字的、按名单生成的）静态解析看不见，差额如实不补。
- 它不判断某条腿值不值得搬：判决来自 `results/smoke_red_recheck.bm-c.json`，
  只那张面说它是红的、且无独立命令，才值得动。
- 它不猜命令。声明式腿的 argv 由 `smoke_red_recheck.py` 从表里逐字取；
  内联腿没有 argv，所以本表只给「要搬什么」，不给「怎么跑」。
