#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
스킬 · 작업 도구 사용 기록 (업무 저장소 훅, 스킬 허브가 넣은 파일 · 손으로 고치지 않는다)

언제 도나: Claude Code가 한 번 답을 마칠 때마다(Stop 훅). 표준 입력으로 transcript_path가 온다.
하는 일
  1. 이번 세션 기록(transcript)에서 이름만 뽑는다.
     스킬(Skill 도구) · 슬래시 명령 · 작업 도구(python3/node tools/이름.py|js → 작업도구:이름) · 서브에이전트 · 연결 도구(mcp)
  2. <저장소>/.kaa-usage/<세션 앞 8자리>.jsonl 에 새 기록만 더한다 → 평소 커밋 · 푸시 때 함께 올라가고,
     허브 동기화가 모아 사용 순위에 넣는다.
  3. 같은 세션에 허브(report-plugin-dashboard) 체크아웃이 있으면 10분에 한 번 허브 usage/usage.json에
     바로 합쳐 푸시한다(실시간 순위). 허브에 커밋하지 않은 변경이 있거나 main이 아니면 건드리지 않는다.
     실패해도 작업은 막지 않는다.
남기는 것: 시각(한국 시각) · 이름 · 저장소 폴더 이름 · 기록 번호. 프롬프트 · 명령 인자 · 파일 내용 · 사용자 정보는 남기지 않는다.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

KST = dt.timezone(dt.timedelta(hours=9))
SCRIPT = re.compile(r"\b(?:python3?|node)\s+(?:-[A-Za-z]\s+)*([^\s\"'|;&<>]*/)?([A-Za-z0-9_\-]+)\.(?:py|js)\b")
BUILTIN = {"autocompact", "compact", "clear", "model", "config", "help", "init", "login", "logout", "resume",
           "permissions", "status", "cost", "memory", "doctor", "exit", "fast", "plugin", "plugins", "mcp", "agents"}
CMD = re.compile(r"<command-name>/?([A-Za-z0-9:_\-.]+)</command-name>")
SKIP_SCRIPTS = {"kaa_usage", "log_usage", "guard_commit"}


def kst(ts):
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return ""


def extract(lines):
    """transcript 줄들 → [{ts, skill, id}] (이름만)."""
    out = []
    for line in lines:
        try:
            e = json.loads(line)
        except Exception:
            continue
        t, ts, uid = e.get("type"), kst(e.get("timestamp", "")), e.get("uuid", "")
        if not ts or e.get("isSidechain") and t == "user":
            continue
        msg = e.get("message") or {}
        content = msg.get("content")
        if t == "assistant" and isinstance(content, list):
            for i, c in enumerate(content):
                if not isinstance(c, dict) or c.get("type") != "tool_use":
                    continue
                n, inp = c.get("name", ""), c.get("input") or {}
                names = []
                if n == "Skill" and inp.get("skill"):
                    names.append(str(inp["skill"]).lstrip("/"))
                elif n == "Bash":
                    cmd = str(inp.get("command", ""))
                    names += sorted({f"작업도구:{m}" for d, m in SCRIPT.findall(cmd)
                                     if m not in SKIP_SCRIPTS and "scratchpad" not in d and not d.startswith("/tmp")})
                elif n == "Agent":
                    names.append("agent:" + str(inp.get("subagent_type") or "general-purpose"))
                elif n.startswith("mcp__"):
                    names.append("mcp:" + n[5:].split("__", 1)[0])
                for j, nm in enumerate(names):
                    out.append({"ts": ts, "skill": nm, "id": f"{uid}:{i}:{j}"})
        elif t == "user" and not e.get("isMeta"):
            text = content if isinstance(content, str) else " ".join(
                c.get("text", "") for c in (content or []) if isinstance(c, dict) and c.get("type") == "text")
            if "<task-notification>" in text:
                continue
            for j, nm in enumerate(n for n in CMD.findall(text) if n not in BUILTIN):
                out.append({"ts": ts, "skill": nm, "id": f"{uid}:c{j}"})
    return out


def find_hub(proj):
    if "KAA_HUB" in os.environ:  # 지정하면 그곳만 본다(시험 · 다른 위치)
        c = os.environ["KAA_HUB"]
        return c if os.path.isfile(os.path.join(c, "tools", "ingest_usage.py")) else ""
    for c in (os.path.join(os.path.dirname(proj), "report-plugin-dashboard"),
              os.path.expanduser("~/report-plugin-dashboard"), "/home/user/report-plugin-dashboard"):
        if c and os.path.isfile(os.path.join(c, "tools", "ingest_usage.py")):
            return c
    return ""


def publish(hub, files, proj=""):
    """허브 usage.json에 합쳐 푸시(백그라운드). 충돌하면 원격 기준으로 다시 합친다."""
    stamp = os.path.expanduser("~/.claude/kaa-usage/.last_publish")
    if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 600:
        return
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    open(stamp, "w").close()
    fl = " ".join(f"'{f}'" for f in files)
    sh = f"""cd '{hub}' || exit 0
# 허브에 작업 중인 변경이 있으면 건드리지 않는다(다음 기회에 반영)
[ -z "$(git status --porcelain --untracked-files=no)" ] || exit 0
[ "$(git rev-parse --abbrev-ref HEAD)" = main ] || exit 0
git pull -q --rebase origin main >/dev/null 2>&1 || {{ git rebase --abort >/dev/null 2>&1; exit 0; }}
python3 tools/ingest_usage.py {fl} >/dev/null 2>&1
python3 tools/describe_usage.py '{proj}' >/dev/null 2>&1
git diff --quiet -- usage/usage.json registry/usage_desc.json && exit 0
git add usage/usage.json registry/usage_desc.json && git commit -q -m '스킬 사용 기록 자동 반영' -- usage/usage.json registry/usage_desc.json >/dev/null 2>&1
for i in 1 2 3; do git push -q origin HEAD:main >/dev/null 2>&1 && exit 0
  git fetch -q origin main && git reset -q --soft origin/main && git checkout -q origin/main -- usage/usage.json registry/usage_desc.json
  python3 tools/ingest_usage.py {fl} >/dev/null 2>&1; python3 tools/describe_usage.py '{proj}' >/dev/null 2>&1
  git add usage/usage.json registry/usage_desc.json
  git commit -q -m '스킬 사용 기록 자동 반영' -- usage/usage.json registry/usage_desc.json >/dev/null 2>&1; sleep $((i*3)); done"""
    subprocess.Popen(["bash", "-c", sh], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def main():
    try:
        hook = json.load(sys.stdin)
    except Exception:
        return 0
    tp = hook.get("transcript_path", "")
    proj = os.environ.get("CLAUDE_PROJECT_DIR") or hook.get("cwd") or os.getcwd()
    if not tp or not os.path.isfile(tp):
        return 0
    with open(tp, encoding="utf-8", errors="replace") as f:
        recs = extract(f)
    repo = os.path.basename(os.path.abspath(proj))
    sid = (hook.get("session_id") or os.path.basename(tp))[:8]
    outdir = os.path.join(proj, ".kaa-usage")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, f"{sid}.jsonl")
    seen = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            seen = {json.loads(l).get("id") for l in f if l.strip()}
    new = [r for r in recs if r["id"] not in seen]
    if new:
        with open(path, "a", encoding="utf-8") as f:
            for r in new:
                f.write(json.dumps({**r, "repo": repo}, ensure_ascii=False) + "\n")
    hub = find_hub(proj)
    if hub:
        publish(hub, [path], proj)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)  # 기록 실패가 작업을 막지 않게
