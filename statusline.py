"""Status line do Claude Code: recebe o JSON da sessao (contexto + limites de uso),
salva para o app da bandeja e imprime uma linha de status no terminal."""
import json
import os
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(BASE, "state")


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
    except Exception:
        data = {}
    os.makedirs(STATE_DIR, exist_ok=True)
    sid = data.get("session_id")
    ctx = data.get("context_window") or {}
    limits = data.get("rate_limits") or {}
    now = time.time()

    if sid:
        write_json(os.path.join(STATE_DIR, f"{sid}.usage.json"), {
            "context_window": ctx,
            "model": (data.get("model") or {}).get("display_name"),
            "transcript_path": data.get("transcript_path"),
            "cwd": data.get("cwd"),
            "updated": now,
        })
    if limits:
        write_json(os.path.join(STATE_DIR, "_limits.json"), {"rate_limits": limits, "updated": now})

    parts = []
    model = (data.get("model") or {}).get("display_name")
    if model:
        parts.append(model)
    if ctx.get("used_percentage") is not None:
        parts.append(f"ctx {ctx['used_percentage']:.0f}%")
    fh = limits.get("five_hour") or {}
    sd = limits.get("seven_day") or {}
    if fh.get("used_percentage") is not None:
        parts.append(f"sessao {fh['used_percentage']:.0f}%")
    if sd.get("used_percentage") is not None:
        parts.append(f"semana {sd['used_percentage']:.0f}%")
    sys.stdout.write(" | ".join(parts))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
