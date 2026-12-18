---
name: spend-guard
description: 为当前对话开启 GitHub Copilot 消耗跟踪与预算护栏。当用户说「开始计费」「盯一下这次任务的花费」「本次任务预算 N」「超预算就停」「结算一下这次花了多少」「在 implement 之后自动开始计费」时使用。
---

# Spend Guard

给当前对话加一个「花费仪表 + 预算护栏」。数据来自 `~/.copilot/session-state/<session>/events.jsonl`。
脚本随本技能提供，就在本消息给出的 base directory 下：`./copilot-spend.py`。

## 谁跑什么（先看这张表）

| 场景 | 命令 | 谁跑 |
| --- | --- | --- |
| 每轮查一次（默认用法） | `--status --budget N` | agent |
| 打任务基线 | `--mark` | agent |
| 任务收尾结算 | `--settle --ledger <csv>` | agent |
| 人工盯屏看数字滚动 | `--live --budget N` | **人类终端** |
| 观察 N 秒后自动结算 | `--live --for N` | agent 可用 |
| 查历史会话 | `--list` / `--session <id>` | 两者皆可 |

> ⚠️ **不要在中途运行不带 `--for` 的 `--live`。** 它会一直刷新直到被 Ctrl-C，
> agent 调用会卡住整轮对话。这是上一版技能最容易被误用的地方。

## 示例 1 · 开启任务

用户说：「开始计费，预算 30」。

```bash
python3 ./copilot-spend.py --status
# TASK=293.41cr/$2.93 TOTAL=293.41cr CALLS=208 MARKED=no

python3 ./copilot-spend.py --mark
# 已在会话 c51a8da8 打基线：293.41 credits（208 次调用）
```

然后回复用户：

> 已开启。任务预算 30 credits（$0.30），起点已记录。

注意 `MARKED=no` 时 `TASK` 等于整个会话的历史消耗，**不要**把它当本次任务数字汇报。

## 示例 2 · 每轮汇报（这是主要用法）

处理每条用户请求前跑一次：

```bash
python3 ./copilot-spend.py --status --budget 30
# TASK=4.20cr/$0.04 TOTAL=297.61cr CALLS=3 MARKED=yes BUDGET=30.00/14% OVER=no
```

在回复**末尾**追加一行：

> 💰 任务 4.20 cr（$0.04）/ 预算 30（14%）

- 只报数字，不解释机制。
- `OVER=yes` 时触发下面的暂停协议。

## 示例 3 · 收尾结算

用户说：「收尾」「结算一下」「写进账本」。

```bash
python3 ./copilot-spend.py --settle --ledger ~/copilot-spent.csv
# 任务结算：12.40 credits（$0.12），11 次调用，6分32秒
# 会话累计：305.81 credits（$3.06）
#   GPT-6.1 Sol    10.10 credits   8 次
#   GPT-6 Luna      2.30 credits   3 次
# 已写入账本 /Users/voidweapon/copilot-spent.csv
# 基线已清除；下个任务请重新 --mark
```

账本列：`finished_at,session,calls,task_credits,usd,total_credits,duration_sec,models`。
首次写入自动加表头，之后追加。不传 `--ledger` 就只打印摘要。

`--settle` 默认会清除基线；如果用户想继续累积，加 `--keep-mark`。

## 示例 4 · 观察一段长任务（可选）

只有用户明确说「盯 60 秒」时才用：

```bash
python3 ./copilot-spend.py --live --for 60 --budget 30
```

到时间自动结算并退出，不会阻塞。

## 自动模式（挂在指定技能之后）

用户可能说「在 implement 后自动开始」。Copilot 没有技能钩子，这是**会话内约定**，要照实说明：

1. 记住触发技能名（如 `implement`、`tdd`、`code-review`，可多个）。
2. 之后每次收到用户输入，先判断是否触发上述技能。
3. 触发且本会话尚未 mark（`--status` 里 `MARKED=no`）时，**先 `--mark`** 再继续原任务。
4. 只自动开启一次，不重复 mark。

## 暂停协议

当 `OVER=yes`，停止新的实质性工作，只输出：

> ⛔ 已超预算：任务 32.10 cr（$0.32）/ 预算 30。已暂停。
> 选项：1) 提高预算继续 2) 换更便宜的模型重做剩余部分 3) 就此收尾

等待用户选择后再继续。

## 常见错误

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 指令发出后长时间无响应 | 跑了阻塞的 `--live` | 改用 `--status`，或加 `--for` |
| 汇报的消耗远超预期 | 没 `--mark`，`TASK` 是整会话 | 先 `--mark` |
| 新任务数字接着上涨 | 上个任务没 `--settle` | 每任务结束跑一次 `--settle` |
| 输出 `NO_SESSION` | 当前会话还没产生调用 | 让用户先发一条消息再试 |
| 脚本报错 | 路径或 python 环境问题 | 如实报告错误，不要假装在跟踪 |

## 硬性约束

- **不得估算**消耗数字，全部来自脚本输出；拿不到就说不拿不到。
- **不得省略**超预算时的暂停动作。
- 用户只是要查历史账单时，用 `--list` / `--session`，不要开启跟踪。
- 不要修改 `~/.copilot` 下的任何文件。
