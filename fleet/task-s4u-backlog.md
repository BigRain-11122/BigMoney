# S4U conversion backlog (tasks registered with the default principal)

One line per task that needs an elevated window to switch to S4U. Law source: 2026-09-29 user
order (every lane task S4U); deal with them the next time an elevated window is open.

- 2026-11-23 Bigmoney-StrategyBench -- registered with the default principal; S4U refused from
  the unelevated host (拒绝访问 / 0x80070005); convert at the next elevated window.
- 2026-12-12 bm-c 轮 2831 实况：Bigmoney-IterationLoop + Bigmoney-LoopWatchdog 均为 InteractiveToken（S4U 律回归面）；当前会话非管理员（IsUserAnAdmin=False），S4U 重注册被拒；候下一次提权窗转换。
