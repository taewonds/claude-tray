"""Hook do Claude Code: grava o status de cada sessao (terminal) em state/<session_id>.json.

Uso (configurado em ~/.claude/settings.json):
    python hook.py running   -> UserPromptSubmit / PostToolUse
    python hook.py done      -> Stop
    python hook.py notify    -> Notification (permissao pendente = "waiting")
    python hook.py start     -> SessionStart
    python hook.py end       -> SessionEnd (remove o terminal da bandeja)
"""
import json
import os
import sys
import time

STATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "running"
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        data = {}
    sid = data.get("session_id")
    if not sid:
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    path = os.path.join(STATE_DIR, f"{sid}.json")

    if action == "end":
        for p in (path, os.path.join(STATE_DIR, f"{sid}.usage.json")):
            try:
                os.remove(p)
            except OSError:
                pass
        return

    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except Exception:
        state = {}

    if action == "notify":
        # idle_prompt = "Claude esta esperando ha 60s" depois de concluir; nao muda o status
        if data.get("notification_type") == "idle_prompt":
            return
        status = "waiting"
    elif action == "start":
        status = state.get("status", "done")
    else:
        status = action

    if state.get("status") != status or "since" not in state:
        state["since"] = time.time()  # inicio do status atual ("executando ha 4 min")
    state.update({
        "session_id": sid,
        "status": status,
        "cwd": data.get("cwd") or state.get("cwd"),
        "transcript_path": data.get("transcript_path") or state.get("transcript_path"),
        "updated": time.time(),
    })
    if action == "running" and data.get("prompt"):
        state["last_prompt"] = " ".join(data["prompt"].split())[:200]
    if action == "notify":
        state["message"] = data.get("message", "")

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.replace(tmp, path)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # nunca atrapalhar o Claude Code
