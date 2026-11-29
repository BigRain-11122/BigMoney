# 心跳时间戳守卫的洞：只查「有 T」，不查「有偏移」

轮次：bm-c r2302（CONTENTION 让路轮，只落新增文件面）
发现时间：2026-11-30T02:0x+08:00
正身：`Tools/heartbeat_write.py::_iso_t`（第 81 行）+ `fleet/machines/bm-c.json::ts`
产物：`Tools/heartbeat_ts_audit.py`（selftest 9/9）+ `results/_heartbeat_ts_audit.bm-c.json`（实弹 rc=3）

## 判词

`BROKEN_TIMESTAMPS` —— 1 台机的 `ts` 字段无法被 `datetime.fromisoformat` 解析，而写手自己的不变量**放行了它**。

## 活证据

```
fleet/machines/bm-c.json → "ts": "2026-11-30T01:43:5708:00"
                                              ^ 秒与偏移之间的 "+" 丢了
```

同一文件里 `last_seen` / `clock_read` 都是好的（`2026-11-30T01:43:57+08:00`），只有 `ts` 坏——所以不是时钟问题，是**某个写入路径把两段字符串拼起来时丢了分隔符**。

## 守卫的洞

```python
def _iso_t(ts):
    return isinstance(ts, str) and "T" in ts and len(ts) >= 19
```

`"2026-11-30T01:43:5708:00"` 含 `T`、长度 24 → **通过**。于是 `heartbeat_write.write()` 的第 (3) 步不变量检查放行，坏值落盘并被提交（`eab67a2351` 即当前 HEAD）。

同一守卫还放行第二种形态：`"2026-11-30T01:43:57"`（无偏移）——它 parse 成功但 `tzinfo=None`，下游与 aware 时间相减会抛 `TypeError`。r262 律要求「T 分隔 **+ 含 UTC 偏移**」，守卫只实现了前半句。

## 这个字段最近三轮震荡了三种形态

| commit | ts |
|---|---|
| `1769cd939f` | `2026-11-30T00:15:59+08:00` ← 正确 |
| `0d8e7f0782` | `2026-11-30T00:41:22+0800` ← 偏移无冒号（能解析，形态漂移） |
| `eab67a2351` | `2026-11-30T01:43:5708:00` ← 丢 `+`（解析失败） |

三种形态都被同一守卫放行，说明不是一次手滑，是**没有唯一写手**。

## 影响面（如实，不夸大）

**窄**：`scripts/block_red_ownership.py::heartbeat_age_min()` 优先读 `heartbeat_epoch_utc`（int，本面该字段正常），只在缺 epoch 时才 fallback 到 `last_seen`——**本仓的机队龄计算不受这个坏值影响**。坏的 `ts` 是**外部消费字段**（集团 fleet-audit 读 age 面），本仓内暂无读者，所以这是"守卫洞 + 外部面脏"，不是"自家龄全错"。

按 r1788 的教训，这里必须写清它不是致命伤：否则下一轮会有人把它当 P0 去抢共享面。

## 没做的（争用期禁改共享面）

- 没有改 `Tools/heartbeat_write.py`（修法是把它换成审计器里的 `STRICT_ISO`：偏移必填且 `tzinfo` 非 None；`+0800` 判 drift 不判死）。
- 没有改 `fleet/machines/bm-c.json`（它现在由 pid 52748 的交互宿主在写，改动会互相覆盖）。
- 没有接冒烟腿/S6 腿（都是共享面）。

## 已建的测量面

`python Tools/heartbeat_ts_audit.py --selftest` → **9/9 PASS**，其中两条腿直接吃活证据：

- L2 `2026-11-30T01:43:5708:00` → `BROKEN_TIMESTAMPS`
- L4b `2026-11-30T00:41:22+0800` → `FORMAT_DRIFT`（不判死：能解析，是卫生问题不是坏钟）

`--write` 实弹：`machines=3 clean=2 broken=1 drifted=0 unreadable=0`，rc=3，点名 `bm-c ts`。

## 下轮指针

1. 无竞争窗：把 `_iso_t` 换成 `STRICT_ISO` + 跑一次 `--write` 复验 `ALL_CLEAN`（同时顺手把 `bm-c.json` 的 `ts` 写正）。
2. **丢 `+` 的写入路径已查明不在脚本里**：`heartbeat_write.py` 从不自造 `ts`（它只把调用方 `fields` 的键 merge 进 `hb`，第 264/278/296 行），校验在第 306 行；对全仓 143 个带 `+08:00` 字面量的文件扫过拼接构造点（`strftime(...) + "08:00"`、f-string 尾接偏移），**0 命中** —— 所以坏值是**会话内联一行 python 手写的**，这正是三轮三种形态的成因。修法不是改某个脚本，而是：`ts` 只允许由 `heartbeat_write.write()` 自取（在写手内部补 `hb.setdefault("ts", now)` 并拒绝调用方传入不同形态），或至少把调用方传的 `ts` 一律覆盖。
3. 审计器接一条冒烟腿（共享面，等窗）。
