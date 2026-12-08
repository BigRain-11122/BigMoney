# 资源共享仲裁看板（量化 × 自媒体）

generated 2026-12-08T18:41:38+08:00 | 契约 v1.0

| 资源 | 实测 | 谁在用 | 规则 |
|---|---|---|---|
| GPU | util 100% · VRAM 14990/16384MB · Comfy 队列 1/0 | media（本机 GPU 归自媒体） | 量化永不申请 GPU |
| CPU | load 24.0% | media 2 个活 · quant 3 个 | heavy 要求 media 空且 load<50 |
| RAM | free 21.39GB | media 占 12.47GB | heavy 需 ≥6GB · light 需 ≥2GB |
| 自媒体排队 | 清单 None 单 · None 已有 None 个产物 · 最近推进 Noneh 前 | media 产线 | 自媒体有活时量化 heavy 让路 |

## 当前在跑

- media pid 14972 · 12530MB · `D:\ComfyUI\python_embeded\python.exe -s D:\ComfyUI\ComfyUI\main.py --listen 127.0.0.1 --port 8188 --disable-sm`
- media pid 18512 · 216MB · `C:\minimaxH3\runtime\h3-managed-v1-20260928\python_embeded\python.exe -s C:\minimaxH3\runtime\h3-managed-v1-20`
- media pid 34468 · 28MB · `D:\ComfyUI\python_embeded\pythonw.exe K:\Fluxgroup\FluxGroup\cph4\fleet\mv-album-001-jay\local-i2v\h3_i2v_albu`
- quant pid 10552 · 101MB · `C:\Users\Dasheng\AppData\Local\Programs\Python\Python313\pythonw.exe -m smoke_test`
- quant pid 24584 · 57MB · `C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -ExecutionPolicy Bypass -File K:\Fluxgrou`
- quant pid 32324 · 24MB · `wscript.exe //B //nologo K:\Fluxgroup\FluxGroup\quant\bigmoney\Tools\InvisibleRunner.vbs powershell.exe -NoPro`

## 最近一次裁决

- tick → **DENY** (STATE_ONLY)
- 证据：{}

## 边界

- 仲裁只决定「开不开新活」，不杀任何正在跑的进程；被拒的格子保持 pending。
- 租约 30 分钟自动过期；执行体崩溃不会永久占坑。
- 自动调参只 ±1 档、每天最多一次、需 ≥24 次决策样本；其余提案只报不改。
