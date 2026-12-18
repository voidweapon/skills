#!/usr/bin/env python3
"""copilot-spend: 追踪 Rider / Copilot 会话的 AI Credits 消耗。

数据来源：~/.copilot/session-state/<session-id>/events.jsonl
  - session.usage_record    每次模型调用，含 tokenDetails（批价 × token 数）
  - session.usage_checkpoint 会话累计 totalNanoAiu（权威值）

口径：credits = nanoAiu / 1e9，与 checkpoint 完全吻合。
     换算美元按 1 credit = $0.01（可用 --usd-per-credit 覆盖）。

用法：
  copilot-spend.py --list                     列出最近会话
  copilot-spend.py --session <id前缀>         汇总指定会话（含自 mark 起的任务消耗）
  copilot-spend.py --mark                     在当前会话打基线（任务从这里开始计）
  copilot-spend.py --live                     实时跟随最新会话
  copilot-spend.py --live --budget 50         任务消耗超 50 credits 时告警
  copilot-spend.py --live --ledger spent.csv  结束时追加一行账本
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

STATE_DIR = Path.home() / ".copilot" / "session-state"
# 基线文件默认放在脚本旁边（避免家目录写入限制），可用环境变量覆盖
MARK_FILE = Path(os.environ.get(
    "COPILOT_SPEND_MARKS",
    Path(__file__).resolve().parent / ".copilot-spend-marks.json"))
NANO = 1e9
USD_PER_CREDIT = 0.01


# ---------- 会话与用量 ----------

def session_files():
    if not STATE_DIR.is_dir():
        return []
    out = []
    for d in STATE_DIR.iterdir():
        f = d / "events.jsonl"
        if f.is_file():
            out.append((f.stat().st_mtime, d.name, f))
    out.sort(reverse=True)
    return out


def record_credits(usage):
    details = (usage.get("copilotUsage") or {}).get("tokenDetails") or []
    if not details:
        return None
    total = 0.0
    for td in details:
        batch = td.get("batchSize") or 0
        if not batch:
            continue
        total += (td.get("tokenCount") or 0) / batch * (td.get("costPerBatch") or 0)
    return total / NANO


def parse(path, offset=0):
    calls, new_offset, checkpoint = [], offset, None
    with open(path, "rb") as fh:
        fh.seek(offset)
        for raw in fh:
            if not raw.endswith(b"\n"):
                break
            new_offset += len(raw)
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            t = obj.get("type")
            data = obj.get("data") or {}
            if t == "session.usage_checkpoint":
                nano = data.get("totalNanoAiu")
                if nano is not None:
                    checkpoint = nano / NANO
            elif t == "session.usage_record":
                u = data.get("usage") or {}
                calls.append({
                    "model": u.get("modelDisplayName") or u.get("model") or "?",
                    "credits": record_credits(u) or 0.0,
                    "in": int(u.get("inputTokens") or 0),
                    "out": int(u.get("outputTokens") or 0),
                    "cache": int(u.get("cacheReadTokens") or 0),
                })
    return calls, new_offset, checkpoint


def summarize(path):
    calls, _, checkpoint = parse(path)
    return calls, sum(c["credits"] for c in calls), checkpoint


def effective(calls_total, checkpoint):
    return checkpoint if checkpoint is not None else calls_total


# ---------- 基线（--mark） ----------

def load_marks():
    try:
        return json.loads(MARK_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_marks(marks):
    MARK_FILE.parent.mkdir(parents=True, exist_ok=True)
    MARK_FILE.write_text(json.dumps(marks, ensure_ascii=False, indent=2))


def set_mark(sid, credits, calls):
    marks = load_marks()
    marks[sid] = {"baseline": credits, "calls": calls,
                  "ts": datetime.now().isoformat(timespec="seconds")}
    save_marks(marks)
    return marks[sid]


def get_mark(sid):
    return load_marks().get(sid)


def clear_mark(sid):
    marks = load_marks()
    if marks.pop(sid, None) is not None:
        save_marks(marks)
        return True
    return False


# ---------- 账本（--ledger） ----------

def append_ledger(path, sid, task_credits, total_credits, calls, duration, by_model, rate):
    p = Path(path).expanduser()
    new = not p.exists()
    p.parent.mkdir(parents=True, exist_ok=True)
    models = ";".join(f"{m}={c:.2f}" for m, (c, _) in
                      sorted(by_model.items(), key=lambda x: -x[1][0]))
    with p.open("a", encoding="utf-8") as fh:
        if new:
            fh.write("finished_at,session,calls,task_credits,usd,total_credits,"
                     "duration_sec,models\n")
        fh.write(",".join([
            datetime.now().isoformat(timespec="seconds"),
            sid[:8],
            str(calls),
            f"{task_credits:.2f}",
            f"{task_credits * rate:.2f}",
            f"{total_credits:.2f}",
            str(int(duration)),
            f'"{models}"',
        ]) + "\n")


# ---------- 输出 ----------

def money(credits, rate):
    return f"${credits * rate:.2f}"


def notify(title, msg):
    try:
        subprocess.run(["osascript", "-e",
                        f'display notification {json.dumps(msg)} with title {json.dumps(title)}'],
                       check=False, capture_output=True)
    except Exception:
        pass
    sys.stdout.write("\a")
    sys.stdout.flush()


def by_model_of(calls):
    out = {}
    for c in calls:
        m = out.setdefault(c["model"], [0.0, 0])
        m[0] += c["credits"]
        m[1] += 1
    return out


def cmd_list(limit, rate):
    rows = session_files()[:limit]
    if not rows:
        print("没有会话记录。先在 Rider 里发一条消息。")
        return
    print(f"{'session':<10} {'calls':>6} {'credits':>9} {'USD':>8} {'任务':>8}  last active")
    for mtime, sid, path in rows:
        calls, total, ck = summarize(path)
        shown = effective(total, ck)
        mark = get_mark(sid)
        task = shown - mark["baseline"] if mark else 0.0
        when = datetime.fromtimestamp(mtime).strftime("%m-%d %H:%M")
        task_col = f"{task:>8.2f}" if mark else f"{'-':>8}"
        print(f"{sid[:8]:<10} {len(calls):>6} {shown:>9.2f} {money(shown, rate):>8} "
              f"{task_col}  {when}")


def cmd_session(sid, rate):
    matches = [p for _, s, p in session_files() if s.startswith(sid)]
    if not matches:
        print(f"未找到会话 {sid}")
        return
    path = matches[0]
    calls, total, ck = summarize(path)
    shown = effective(total, ck)
    mark = get_mark(path.parent.name)

    print(f"会话 {path.parent.name}")
    print(f"调用 {len(calls)} 次，累计 {shown:.2f} credits（{money(shown, rate)}）")
    if mark:
        task = shown - mark["baseline"]
        print(f"自 {mark['ts']} 起：{task:.2f} credits（{money(task, rate)}），"
              f"新增 {len(calls) - mark['calls']} 次调用")
    if ck is not None and abs(ck - total) > 0.01:
        print(f"  注意：逐条求和 {total:.2f} 与 checkpoint {ck:.2f} 不一致")
    print(f"tokens: in={sum(c['in'] for c in calls):,} "
          f"out={sum(c['out'] for c in calls):,} "
          f"cache_read={sum(c['cache'] for c in calls):,}")
    for m, (cr, n) in sorted(by_model_of(calls).items(), key=lambda x: -x[1][0]):
        print(f"  {m:<26} {cr:>7.2f} credits  {n:>4} 次")


def cmd_mark(sid_prefix, rate):
    rows = session_files()
    if not rows:
        print("没有会话记录。先在 Rider 里发一条消息。")
        return
    target = rows[0]
    if sid_prefix:
        found = [r for r in rows if r[1].startswith(sid_prefix)]
        if not found:
            print(f"未找到会话 {sid_prefix}")
            return
        target = found[0]
    _, sid, path = target
    calls, total, ck = summarize(path)
    shown = effective(total, ck)
    mark = set_mark(sid, shown, len(calls))
    print(f"已在会话 {sid[:8]} 打基线：{shown:.2f} credits（{len(calls)} 次调用）")
    print(f"之后的任务消耗从 0 开始计，mark 已存 {MARK_FILE}")


def cmd_settle(ledger, rate, keep_mark):
    """结束当前任务：结算、写账本、清基线。非阻塞，适合 agent 收尾调用。"""
    rows = session_files()
    if not rows:
        print("NO_SESSION")
        return
    _, sid, path = rows[0]
    calls, total, ck = summarize(path)
    shown = effective(total, ck)
    mark = get_mark(sid)

    if mark:
        task = shown - mark["baseline"]
        task_calls = len(calls) - mark["calls"]
        sub = calls[mark["calls"]:]
        try:
            duration = (datetime.now() - datetime.fromisoformat(mark["ts"])).total_seconds()
        except Exception:
            duration = 0
    else:
        task, task_calls, sub, duration = shown, len(calls), calls, 0

    bm = by_model_of(sub)
    print(f"任务结算：{task:.2f} credits（{money(task, rate)}），{task_calls} 次调用，"
          f"{int(duration // 60)}分{int(duration % 60)}秒")
    print(f"会话累计：{shown:.2f} credits（{money(shown, rate)}）")
    for m, (cr, n) in sorted(bm.items(), key=lambda x: -x[1][0]):
        print(f"  {m:<26} {cr:>7.2f} credits  {n:>4} 次")

    if ledger:
        append_ledger(ledger, sid, task, shown, task_calls, duration, bm, rate)
        print(f"已写入账本 {Path(ledger).expanduser()}")

    if mark and not keep_mark:
        clear_mark(sid)
        print("基线已清除；下个任务请重新 --mark")


def cmd_live(budget, once, interval, rate, idle_switch, ledger, for_seconds=None):
    rows = session_files()
    if not rows:
        print("没有会话记录。先在 Rider 里发一条消息。")
        return

    _, sid, path = rows[0]
    offset, calls, total, checkpoint = 0, [], 0.0, None
    start, last_mtime, alerted = time.time(), rows[0][0], set()

    mark = get_mark(sid)
    base_credits = mark["baseline"] if mark else 0.0
    base_calls = mark["calls"] if mark else 0
    base_start = start

    print(f"跟随会话 {sid[:8]}   预算: "
          f"{f'{budget:.2f} credits（{money(budget, rate)}）' if budget else '未设置'}"
          f"{'   [已应用 mark]' if mark else ''}   Ctrl-C 结束\n")

    def state():
        shown = effective(total, checkpoint)
        task = shown - base_credits
        return shown, task

    def render():
        shown, task = state()
        elapsed = int(time.time() - start)
        line = (f"\r[{elapsed//60:02d}:{elapsed%60:02d}] "
                f"任务 {task:7.2f} cr ({money(task, rate)}) | "
                f"总会话 {shown:7.2f} | {len(calls)-base_calls:>3} 次")
        if budget:
            line += f" | 预算 {budget:.2f} ({task/budget*100:5.1f}%)"
            if task >= budget:
                line += "  超支!"
        sys.stdout.write(line + "     ")
        sys.stdout.flush()
        return task

    def finish(reason):
        shown, task = state()
        duration = time.time() - base_start
        print(f"\n{reason}：任务 {task:.2f} credits（{money(task, rate)}），"
              f"总会话 {shown:.2f}，{len(calls)-base_calls} 次调用，"
              f"{int(duration//60)}分{int(duration%60)}秒")
        for m, (cr, n) in sorted(by_model_of(calls[base_calls:]).items(),
                                 key=lambda x: -x[1][0]):
            print(f"  {m:<26} {cr:>7.2f} credits  {n:>4} 次")
        if ledger:
            append_ledger(ledger, sid, task, shown, len(calls) - base_calls,
                          duration, by_model_of(calls[base_calls:]), rate)
            print(f"  已写入账本 {ledger}")

    try:
        while True:
            new, offset, ck = parse(path, offset)
            if ck is not None:
                checkpoint = ck
            for c in new:
                total += c["credits"]
                calls.append(c)

            if new or checkpoint is not None:
                task = render()
                if budget:
                    for pct in (50, 80, 100):
                        if task >= budget * pct / 100 and pct not in alerted:
                            alerted.add(pct)
                            notify("Copilot 预算", f"任务已用 {task:.2f}/{budget:.2f} credits（{pct}%）")

            if once:
                print()
                return

            if for_seconds and time.time() - start >= for_seconds:
                finish(f"{int(for_seconds)} 秒观察结束")
                return

            newest = session_files()
            if newest and newest[0][2] != path and time.time() - last_mtime > idle_switch:
                finish("新会话开始，上一任务结算")
                _, sid, path = newest[0]
                offset, calls, total, checkpoint, alerted = 0, [], 0.0, None, set()
                start, last_mtime = time.time(), newest[0][0]
                mark = get_mark(sid)
                base_credits = mark["baseline"] if mark else 0.0
                base_calls = mark["calls"] if mark else 0
                base_start = start
                print(f"\n跟随会话 {sid[:8]}")
                continue

            if path.exists():
                last_mtime = max(last_mtime, path.stat().st_mtime)
            time.sleep(interval)
    except KeyboardInterrupt:
        finish("本任务结束")


def cmd_status(budget, rate, as_json):
    """给 Skill / 脚本用的一行式状态。"""
    rows = session_files()
    if not rows:
        payload = {"ok": False, "error": "no_session"}
        print(json.dumps(payload) if as_json else "NO_SESSION")
        return
    _, sid, path = rows[0]
    calls, total, ck = summarize(path)
    shown = effective(total, ck)
    mark = get_mark(sid)
    task = shown - mark["baseline"] if mark else shown
    task_calls = len(calls) - (mark["calls"] if mark else 0)
    over = bool(budget) and task >= budget
    pct = (task / budget * 100) if budget else None

    if as_json:
        print(json.dumps({
            "ok": True, "session": sid[:8], "task_credits": round(task, 2),
            "task_calls": task_calls, "total_credits": round(shown, 2),
            "usd": round(task * rate, 2), "budget": budget,
            "percent": round(pct, 1) if pct is not None else None,
            "marked": bool(mark), "over_budget": over,
        }, ensure_ascii=False))
    else:
        print(f"TASK={task:.2f}cr/${task*rate:.2f} TOTAL={shown:.2f}cr "
              f"CALLS={task_calls} MARKED={'yes' if mark else 'no'}"
              + (f" BUDGET={budget:.2f}/{pct:.0f}% OVER={'yes' if over else 'no'}"
                 if budget else ""))


def main():
    ap = argparse.ArgumentParser(description="追踪 GitHub Copilot 会话消耗（credits）")
    ap.add_argument("--list", action="store_true", help="列出最近会话")
    ap.add_argument("--session", metavar="ID", help="汇总指定会话（前缀匹配）")
    ap.add_argument("--mark", nargs="?", const="", metavar="ID",
                    help="在当前（或指定）会话打任务基线")
    ap.add_argument("--live", action="store_true", help="实时跟随最新会话")
    ap.add_argument("--budget", type=float, metavar="CREDITS", help="任务预算（credits）")
    ap.add_argument("--ledger", metavar="CSV", help="任务结束时追加账本行")
    ap.add_argument("--once", action="store_true", help="跟随模式跑一轮后退出")
    ap.add_argument("--status", action="store_true", help="输出一行当前任务状态（供 Skill 调用）")
    ap.add_argument("--settle", action="store_true", help="结束任务：结算 + 写账本 + 清基线")
    ap.add_argument("--keep-mark", action="store_true", help="配合 --settle，保留基线不清除")
    ap.add_argument("--for", dest="for_seconds", type=float, metavar="SEC",
                    help="配合 --live：观察 SEC 秒后自动结算退出（非阻塞用法）")
    ap.add_argument("--json", action="store_true", help="配合 --status 输出 JSON")
    ap.add_argument("--interval", type=float, default=2.0, help="刷新间隔（秒）")
    ap.add_argument("--limit", type=int, default=10, help="--list 条数")
    ap.add_argument("--usd-per-credit", type=float, default=USD_PER_CREDIT,
                    help="1 credit 折算美元，默认 0.01")
    args = ap.parse_args()
    rate = args.usd_per_credit

    if args.mark is not None:
        cmd_mark(args.mark or None, rate)
    elif args.settle:
        cmd_settle(args.ledger, rate, args.keep_mark)
    elif args.status:
        cmd_status(args.budget, rate, args.json)
    elif args.session:
        cmd_session(args.session, rate)
    elif args.live:
        cmd_live(args.budget, args.once, args.interval, rate, 60, args.ledger,
                 args.for_seconds)
    else:
        cmd_list(args.limit, rate)


if __name__ == "__main__":
    main()
