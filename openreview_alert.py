"""Watch decisions and new replies on OpenReview API v2."""
import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from urllib.parse import parse_qs, urlparse


def error_details(exc, secrets=()):
    """Extract SDK message/status only; never serialize its payload or details."""
    payload = exc.args[0] if exc.args else None
    status = None
    name = type(exc).__name__
    message = ""
    if isinstance(payload, dict):
        status = payload.get("status") or payload.get("statusCode")
        name = payload.get("name", name)
        message = payload.get("message", "")
    elif isinstance(payload, str):
        message = payload
    elif isinstance(payload, list) and all(isinstance(x, str) for x in payload):
        message = "; ".join(payload)
    cause = exc
    visited = set()
    while cause is not None and id(cause) not in visited:
        visited.add(id(cause))
        response = getattr(cause, "response", None)
        if response is not None:
            status = status or response.status_code
        cause = cause.__cause__ or cause.__context__
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    text = f"{name}: {message if isinstance(message, str) else '服务器未提供文本错误说明'}"
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(secret, "[已隐藏]")
    text = re.sub(r"(?i)Bearer\s+\S+", "Bearer [已隐藏]", text)
    text = re.sub(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[令牌已隐藏]", text)
    text = re.sub(r"(?i)((?:password|token|authorization|secret)[\w-]*[\"']?\s*[:=]\s*)[^\s,;]+",
                  r"\1[已隐藏]", text)
    text = " ".join(text.split())[:700]
    text = terminal_text(text)
    return status, f"HTTP {status} / {text}" if status else text


def value(content, key, default=None):
    item = content.get(key, default)
    return item.get("value", default) if isinstance(item, dict) else item


def log(message):
    print(f"[{datetime.now().astimezone().isoformat(timespec='seconds')}] {message}", flush=True)


def save_status(path, status):
    """One local health indicator for the default watch, without account data."""
    if not path:
        return
    try:
        path.write_text(f"{datetime.now().astimezone().isoformat(timespec='seconds')} {status}\n",
                        encoding="utf-8")
    except OSError:
        log("无法写入监控状态文件，请以终端为准。")


def terminal_text(text):
    # Remote titles/decisions must not inject terminal control sequences.
    return " ".join("".join(c for c in str(text) if c.isprintable()).split())


def show_results(results, status, demo=False, finished=False):
    """Redraw the alert after every poll so ordinary logs cannot bury it."""
    color = sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    width = max(20, min(shutil.get_terminal_size((80, 24)).columns - 1, 96))

    def styled(text, code):
        return f"\033[{code}m{text}\033[0m" if color else text

    if color:
        # Clear the visible screen, retain scrollback for troubleshooting.
        print("\033[2J\033[H", end="")
    bar = "=" * width
    heading = "DEMO / 提醒效果预览" if demo else "OPENREVIEW ALERT"
    lines = [styled(bar, "1;93"),
             styled(heading.center(width), "1;30;103"),
             styled("OpenReview · 发现更新" if not demo else "以下均为模拟结果，不是真实投稿", "1;93"),
             styled(bar, "1;93"), ""]
    for venue, paper, decision in results.values():
        result_color = "1;92" if decision.lower().startswith("accept") else (
            "1;91" if decision.lower().startswith("reject") else "1;93")
        lines.extend([
            styled(f"  {terminal_text(venue)} #{paper.number}   >>> {terminal_text(decision)} <<<", result_color),
            "  " + terminal_text(value(paper.content, "title", "")),
            styled(f"  https://openreview.net/forum?id={terminal_text(paper.id)}", "1;96"),
            "",
        ])
    lines.extend([styled(bar, "1;93"), terminal_text(status),
                  "演示结束；未登录、未查询论文。" if demo else
                  "检查结束。" if finished else "结果保留在屏幕上；监控继续，Ctrl+C 停止。",
                  datetime.now().astimezone().isoformat(timespec="seconds")])
    print("\n".join(lines), flush=True)


def ring():
    for i in range(3):
        if i:
            time.sleep(0.2)
        if sys.platform == "darwin":
            try:
                subprocess.run(["/usr/bin/afplay", "/System/Library/Sounds/Ping.aiff"],
                               check=True, capture_output=True, timeout=5)
                continue
            except (OSError, subprocess.SubprocessError):
                pass
        print("\a", end="", flush=True)


def notify(title, message, *, result=False):
    if result:
        ring()
    if sys.platform == "darwin":
        # Pass remote text as arguments, never interpolate into AppleScript code.
        script = ('on run argv\n'
                  'display notification (item 2 of argv) with title (item 1 of argv)\n'
                  'end run\n')
        try:
            result = subprocess.run(["osascript", "-", title, message], input=script,
                                    text=True, capture_output=True, timeout=15)
            if result.returncode:
                log("系统通知未成功；请查看本终端输出。")
        except (OSError, subprocess.TimeoutExpired):
            log("系统通知未成功；请查看本终端输出。")


def identifier(raw, kind):
    """Accept IDs and browser links without sending arbitrary URLs to the SDK."""
    raw = raw.strip()
    if "://" in raw:
        url = urlparse(raw)
        if url.scheme != "https" or url.hostname not in ("openreview.net", "www.openreview.net") or url.path.rstrip("/") != "/" + kind:
            raise ValueError(f"请使用 OpenReview 的 /{kind}?id=... 链接")
        ids = parse_qs(url.query).get("id", [])
        raw = ids[0] if len(ids) == 1 else ""
    pattern = r"[A-Za-z0-9_-]+" if kind == "forum" else r"[A-Za-z0-9_.~-]+(?:/[A-Za-z0-9_.~-]+)*"
    if not re.fullmatch(pattern, raw):
        raise ValueError(f"无效的 {kind} ID")
    return raw


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="OpenReview 决定与新回复提醒 · API v2")
    parser.add_argument("--forum", action="append", default=[], metavar="URL_OR_ID",
                        help="论文链接或 forum ID，可重复传入")
    parser.add_argument("--venue", help="会议 group 链接或 venue ID")
    parser.add_argument("--number", type=int, help="投稿编号，配合 --venue 使用")
    parser.add_argument("--all", action="store_true", help="查找本人在 --venue 下的全部投稿")
    parser.add_argument("--event", choices=["decision", "reply", "both"], default="decision",
                        help="正式决定、所有新回复或两者，默认 decision")
    parser.add_argument("--interval", type=int, default=None, help="检查间隔秒数，默认 180，最小 30")
    parser.add_argument("--once", action="store_true", help="只检查一次")
    parser.add_argument("--keep", action="store_true", help="所有论文出决定后仍继续检查变更")
    parser.add_argument("--status-file", type=Path, help="将最近一次状态写入指定文件")
    parser.add_argument("--test-alert", action="store_true", help="模拟提醒和三声提示音，无需登录")
    args = parser.parse_args(argv)
    if args.test_alert:
        return args
    if not (args.forum or args.venue or args.number or args.all):
        if not sys.stdin.isatty():
            parser.error("请提供 --forum 或 --venue")
        target = input("粘贴论文链接、forum ID 或会议 ID：").strip()
        if "/group?" in target or ("/" in target and "://" not in target):
            args.venue = target
            number = input("投稿编号（回车查本人全部投稿）：").strip()
            if number and not number.isdecimal():
                parser.error("投稿编号必须为正整数")
            args.number = int(number) if number else None
        else:
            args.forum = [target]
        if args.interval is None and not args.once:
            interval = input("检查间隔秒数（回车默认 180）：").strip()
            if interval and not interval.isdecimal():
                parser.error("检查间隔必须为整数")
            args.interval = int(interval) if interval else None
    try:
        args.forum = list(dict.fromkeys(identifier(f, "forum") for f in args.forum))
        if args.venue:
            args.venue = identifier(args.venue, "group")
    except ValueError as exc:
        parser.error(str(exc))
    if args.interval is None:
        args.interval = 180
    if args.interval < 30:
        parser.error("--interval 至少为 30 秒")
    if args.all and (args.number is not None or args.forum):
        parser.error("--all 不能与 --number 或 --forum 同用")
    if not (args.forum or args.venue) or (args.number is not None and not args.venue):
        parser.error("请指定 --venue 会议 ID")
    if args.number is not None and (args.number <= 0 or len(args.forum) > 1):
        parser.error("--number 需要正整数，最多可同时指定一个 forum")
    args.all = not args.forum and args.number is None
    return args


def submission_venue(paper):
    domain = getattr(paper, "domain", None)
    if domain:
        return domain
    for invitation in paper.invitations or []:
        if "/-/" in invitation:
            return invitation.split("/-/")[0]
    raise RuntimeError("无法识别会议，请使用 --venue 指定会议 ID。")


def submissions(client, args, identities):
    configs = {}

    def config(venue):
        if venue not in configs:
            configs[venue] = client.get_group(venue).content or {}
        return configs[venue]

    if args.forum:
        papers = {}
        for forum in args.forum:
            paper = client.get_note(forum)
            if paper.id != forum:
                raise RuntimeError("返回的论文与指定链接不符。")
            papers[forum] = paper
    else:
        invitation = value(config(args.venue), "submission_id", f"{args.venue}/-/Submission")
        if args.number:
            matches = client.get_notes(invitation=invitation, number=args.number, limit=2)
            if len(matches) != 1:
                raise RuntimeError("无法唯一定位该投稿，请核对编号或提供论文链接。")
            papers = {matches[0].id: matches[0]}
        else:
            papers = {p.id: p for identity in identities for p in client.get_all_notes(
                invitation=invitation, content={"authorids": identity})}
    if not papers:
        raise RuntimeError("未找到当前账号的投稿，请核对账号、会议或改用论文链接。")
    for paper in papers.values():
        if getattr(paper, "ddate", None) or paper.forum != paper.id or not paper.number:
            raise RuntimeError("请使用有效投稿的 forum 链接。")
        venue = args.venue or submission_venue(paper)
        settings = config(venue)
        invitation = value(settings, "submission_id", f"{venue}/-/Submission")
        if invitation not in (paper.invitations or []) or (args.number and args.number != paper.number):
            raise RuntimeError("会议、投稿类型或编号不匹配，请核对目标。")
        yield venue, paper, settings


def decision_records(venue, paper, replies, config):
    """Match only this submission's decision invitation and configured field."""
    names = {"Decision", "Final_Decision", value(config, "decision_name", "Decision")}
    prefixes = {"Submission", "Paper", value(config, "submission_name", "Submission")}
    expected = {f"{venue}/{prefix}{paper.number}/-/{name}" for prefix in prefixes for name in names}
    field = value(config, "decision_field_name", "decision")
    for reply in replies:
        if not expected.intersection(reply.get("invitations") or []):
            continue
        decision = value(reply.get("content") or {}, field)
        if not isinstance(decision, str):
            continue
        decision = terminal_text(decision)
        if decision.lower() in {"", "pending", "tbd", "n/a", "no decision", "undecided", "none"}:
            continue
        yield reply["id"], decision


def check(client, args, identities):
    snapshots = {}
    for venue, paper, config in submissions(client, args, identities):
        replies = [note.to_json() for note in client.get_all_notes(forum=paper.id)]
        if not any(note.get("id") == paper.id for note in replies):
            raise ValueError("未获取完整论坛数据，无法判断。")
        replies = [r for r in replies if r.get("forum") == paper.id
                   and r.get("id") != paper.id and not r.get("ddate")]
        decisions = dict(decision_records(venue, paper, replies, config))
        snapshots[paper.id] = (venue, paper, replies, decisions)
    return snapshots


class Watch:
    def __init__(self):
        self.replies = {}
        self.results = {}

    def update(self, snapshots, event):
        alerts = []
        for forum, (venue, paper, replies, decisions) in snapshots.items():
            ids = {reply["id"] for reply in replies}
            seen = self.replies.setdefault(forum, ids.copy())
            if event != "reply":
                for note_id, decision in decisions.items():
                    key = (forum, note_id)
                    if key not in self.results or self.results[key][2] != decision:
                        self.results[key] = (venue, paper, decision)
                        alerts.append(self.results[key])
            if event != "decision":
                for reply in replies:
                    note_id = reply["id"]
                    if note_id in seen or (event == "both" and note_id in decisions):
                        continue
                    kind = (reply.get("invitations") or ["Reply"])[0].split("/")[-1]
                    label = "新回复 · " + terminal_text(kind)
                    self.results[forum, note_id] = (venue, paper, label)
                    alerts.append((venue, paper, label))
            seen.update(ids)
        return alerts


def login(args, username, password):
    import openreview

    client = openreview.api.OpenReviewClient(
        baseurl="https://api2.openreview.net", username=username, password=password)
    request = client.session.request

    def bounded_request(*a, **kw):
        kw.setdefault("timeout", (15, 45))
        return request(*a, **kw)

    client.session.request = bounded_request
    identities = set()
    if args.all:
        profile = client.get_profile(client.profile.id)
        identities = {profile.id, username.lower()}
        identities.update(value(profile.content, "emailsConfirmed", []) or [])
    return client, identities


def monitor(args, username, password):
    watch = Watch()
    client = None
    failures = 0
    while True:
        started = time.monotonic()
        try:
            if client is None:
                log("正在登录 OpenReview…")
                client, identities = login(args, username, password)
            snapshots = check(client, args, identities)
        except Exception as exc:
            failures += 1
            status, detail = error_details(exc, (password, username, getattr(client, "token", "")))
            phase = "登录" if client is None else "检查"
            log(f"{phase}失败，无法判断是否有更新。{detail}")
            save_status(args.status_file, f"{phase}失败")
            if failures == 1 or failures % 10 == 0:
                notify("OpenReview 检查失败", "请查看终端提示。")
            if (args.once or status in (400, 403, 404) or isinstance(exc, RuntimeError)
                    or (client is None and status == 401) or isinstance(exc, (ImportError, EOFError))):
                return 1
            if status == 401:
                client = None
            log(f"{args.interval} 秒后重试，Ctrl+C 停止。")
            time.sleep(args.interval)
            continue

        failures = 0
        alerts = watch.update(snapshots, args.event)
        decided = sum(bool(decisions) for _, _, _, decisions in snapshots.values())
        summary = f"检查成功 · {decided}/{len(snapshots)} 篇已有可见正式决定"
        if args.event != "decision":
            summary += f" · 当前可见回复 {sum(len(s[2]) for s in snapshots.values())} 条"
        if alerts:
            venue, paper, event = alerts[0]
            extra = f"（共 {len(alerts)} 条更新）" if len(alerts) > 1 else ""
            notify(f"OpenReview · {terminal_text(venue)}", f"#{paper.number} {event}{extra}", result=True)
        finished = args.once or (args.event == "decision" and not args.keep and decided == len(snapshots))
        save_status(args.status_file, summary + (" · 已提醒" if alerts else ""))
        if watch.results:
            show_results(watch.results, summary, finished=finished)
        else:
            log(summary)
            for venue, paper, _, _ in snapshots.values():
                print(f"  {terminal_text(venue)} #{paper.number} · {terminal_text(value(paper.content, 'title', ''))}"
                      f"\n  https://openreview.net/forum?id={terminal_text(paper.id)}", flush=True)
        if finished:
            return 0
        time.sleep(max(1, args.interval - (time.monotonic() - started)))


def main(argv=None):
    try:
        args = parse_args(argv)
        if args.test_alert:
            from types import SimpleNamespace
            sample = SimpleNamespace(number=123, id="DEMO", content={"title": {"value": "演示论文"}})
            show_results({"demo": ("Demo", sample, "Accept (Poster)")}, "模拟提醒，不代表真实结果。", demo=True)
            notify("OpenReview 模拟提醒", "三声提示音测试，无真实查询", result=True)
            return 0
        target = " ".join(args.forum) or "全部本人投稿"
        if args.number:
            target = f"#{args.number}"
        cadence = "单次检查" if args.once else f"间隔 {args.interval} 秒 · Ctrl+C 停止"
        log(f"{args.venue or 'OpenReview'} · {target} · {args.event} · {cadence}")
        save_status(args.status_file, "等待登录")
        username = (os.environ.get("OPENREVIEW_USERNAME") or input("OpenReview 登录邮箱：")).strip()
        password = os.environ.get("OPENREVIEW_PASSWORD")
        if not password and not sys.stdin.isatty():
            log("请在交互式终端登录，或设置 OPENREVIEW_PASSWORD。")
            return 1
        password = password or getpass.getpass("OpenReview 密码（不显示、不保存）：")
        if not username or not password:
            log("登录邮箱及密码不能为空。")
            return 1
        return monitor(args, username, password)
    except (KeyboardInterrupt, EOFError):
        print("\n检查已停止。")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
