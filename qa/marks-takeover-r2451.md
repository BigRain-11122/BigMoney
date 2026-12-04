# r2451 · marks 盘中证据车道：近 15 日只剩 6 日

- 工具：`scripts/update_intraday_marks.py --coverage`（只读）
- 读数（2026-12-04 08:2x）：`6/15 trading days present (last 15)`，最后在位 `2026-12-02`；
  缺 `2026-11-13,11-16,11-17,11-23,11-24,11-25,11-27,12-01,12-03`
- 车道登记（`results/data_lane_freshness.json`）：lane=marks verdict=behind_1d，owner=bm-b，
  `host_last_seen=2026-10-30T12:43:06+08:00`（age 835.5h，host_alive=false），
  `declared_takeover_by=bm-c`，`loss_mode`=盘中 tick 采集，缺一天即不可重建
- 判据：脚本自带 takeover 门=非属主机 + 属主心跳 ≥ TAKEOVER_STALE_MIN 停跳才允许，
  且 takeover 戳进每条 mark 行（出处随行）
- 本轮动作：`Tools/register_intraday_marks_task.ps1` 增加 `-Takeover` 开关（默认关，bm-b 自身注册不变），
  以 `& .\Tools\register_intraday_marks_task.ps1 -Takeover` 注册 `Bigmoney-IntradayMarks`
- 实弹验证：`python scripts/update_intraday_marks.py --takeover` → `no-op (outside trading window, 08:15)` rc=0；
  `schtasks /query /tn Bigmoney-IntradayMarks /xml` → Arguments 含 `--takeover`，
  StartBoundary `2026-12-04T09:25:00+08:00`，Interval `PT10M`
- 未证：今天 09:30 之后的首条 tick 是否落盘（本轮在盘中之前收轮，须下一轮或 15:00 后核 `--coverage` 前移）
