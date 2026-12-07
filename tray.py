"""Claude Tray - status de cada terminal do Claude Code na bandeja do Windows.

- Um icone por terminal: spinner (executando), check (concluido), ! (aguardando voce).
  O numero no icone/selo e o numero do terminal (ordem de abertura).
- Um icone de uso geral: anel que enche conforme a sessao (5h) ou a semana e consumida (mostra % usado).
- Clique em qualquer icone: painel com sessao (5h), limite semanal e contexto de cada terminal.
- Clique direito: menu de configuracoes (icones visiveis, esquema de cores, etc.), salvo em config.json.
"""
import ctypes
import ctypes.wintypes
import glob
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import winreg
from datetime import datetime

import pystray
from PIL import Image, ImageDraw, ImageFont, ImageTk

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.path.join(BASE, "state")
CONFIG_PATH = os.path.join(BASE, "config.json")
CLAUDE_DIR = os.path.join(os.path.expanduser("~"), ".claude")
SESSIONS_DIR = os.path.join(CLAUDE_DIR, "sessions")
PROJECTS_DIR = os.path.join(CLAUDE_DIR, "projects")
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup\Claude Tray.lnk")

ORANGE = (217, 119, 87)
GREEN = (63, 185, 80)
AMBER = (227, 179, 65)
RED = (248, 81, 73)
GRAY = (110, 118, 129)
WHITE = (255, 255, 255)
BLACK = (20, 20, 22)

SIZE = 64
FRAMES = 12

SCHEMES = {
    "auto": "Automático (segue o tema do Windows)",
    "color": "Colorido",
    "white": "Branco (barra escura)",
    "black": "Preto (barra clara)",
}

POPUP_THEMES = {
    "dark": dict(bg="#1e1f22", fg="#e6e6e6", muted="#9aa0a6", track="#34363b",
                 border="#3a3b3f", hint="#5f6368"),
    "light": dict(bg="#f7f7f8", fg="#1f1f1f", muted="#5f6368", track="#dcdde0",
                  border="#c9cacd", hint="#9aa0a6"),
}

DEFAULT_CONFIG = {
    "show_usage": True,        # icone de uso geral
    "show_terminals": True,    # um icone por terminal
    "show_numbers": True,      # numero do terminal no icone
    "scheme": "color",         # auto | color | white | black
    "usage_metric": "five_hour",  # five_hour | seven_day (o que o anel mostra)
    "notify": "mini",          # mini (discreta, do app) | windows (padrao) | off
    "click_minimizes": True,   # clicar no icone de um terminal que ja esta na frente minimiza
    "sound_done": True,        # som discreto quando um terminal fica pronto
    "sound_waiting": True,     # som (diferente) quando um terminal pede permissao
}


# ---------------------------------------------------------------- configuracao
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULT_CONFIG})
    except Exception:
        pass
    if isinstance(cfg["notify"], bool):  # config antiga (liga/desliga)
        cfg["notify"] = "mini" if cfg["notify"] else "off"
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)


def windows_light_taskbar():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "SystemUsesLightTheme")[0] == 1
    except OSError:
        return False


def effective_scheme(scheme):
    if scheme == "auto":
        return "black" if windows_light_taskbar() else "white"
    return scheme


def set_startup(enabled):
    if not enabled:
        try:
            os.remove(STARTUP_LNK)
        except OSError:
            pass
        return
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    script = os.path.abspath(__file__)
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{STARTUP_LNK}');"
          f"$s.TargetPath='{pyw}';$s.Arguments='\"{script}\"';$s.WorkingDirectory='{BASE}';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


# ---------------------------------------------------------------- utilidades
def font(size, bold=True):
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def pid_alive(pid):
    try:
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259
    except Exception:
        return False


def to_epoch(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e12 else v
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def fmt_reset(v, long=False):
    t = to_epoch(v)
    if not t:
        return ""
    if t - time.time() <= 0:
        return "reinicia agora"
    # mostra o horario em que reinicia (ex.: "reinicia às 22:40", "reinicia amanhã às 03:00")
    dt = datetime.fromtimestamp(t)
    days = (dt.date() - datetime.now().date()).days
    if days == 0:
        when = ""
    elif days == 1:
        when = "amanhã "
    else:
        dias = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
        when = f"{dias[dt.weekday()]} {dt:%d/%m} "
    return f"reinicia {when}às {dt:%H:%M}"


def fmt_tokens(n):
    return f"{n / 1000:.0f}k" if n >= 1000 else str(n)


def transcript_context(path):
    """Fallback: calcula tokens de contexto a partir do ultimo uso registrado no transcript."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400_000))
            lines = f.read().decode("utf-8", "ignore").splitlines()
        for line in reversed(lines):
            if '"usage"' not in line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if obj.get("isSidechain"):
                continue
            u = (obj.get("message") or {}).get("usage")
            if u:
                return (u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                        + u.get("cache_creation_input_tokens", 0))
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- som
SOUNDS_DIR = os.path.join(BASE, "sounds")
SOUND_VERSION = 3 # mude para regerar os arquivos se o som for alterado
# (frequencia Hz, inicio em s) de cada nota: tons medios/graves, nada agudo
SOUND_NOTES = {
    "done": [(523.3, 0.0), (659.3, 0.12)],     # do5 -> mi5: "dim-dom" suave
    "waiting": [(440.0, 0.0), (440.0, 0.20)],  # la4 duas vezes: "tum-tum" grave
}
SOUND_VOLUME = 0.07  # bem discreto (pico ~7%)
NOTE_LEN = 0.45


def sound_path(kind):
    return os.path.join(SOUNDS_DIR, f"{kind}-v{SOUND_VERSION}.wav")


def ensure_sounds():
    """Gera os sons uma vez (WAV pequeno, sem depender de arquivos do Windows)."""
    import math
    import struct
    import wave
    os.makedirs(SOUNDS_DIR, exist_ok=True)
    for old in os.listdir(SOUNDS_DIR):  # remove versoes antigas do som
        if old.endswith(".wav") and not old.endswith(f"-v{SOUND_VERSION}.wav"):
            try:
                os.remove(os.path.join(SOUNDS_DIR, old))
            except OSError:
                pass
    rate = 48000  # taxa nativa da maioria das placas de som
    for kind, notes in SOUND_NOTES.items():
        path = sound_path(kind)
        if os.path.exists(path):
            continue
        n = int(rate * NOTE_LEN)
        samples = [0.0] * (round(notes[-1][1] * rate) + n)
        for freq, start in notes:
            offset = round(start * rate)  # posicao inteira exata (antes, arredondar float pulava amostras = estalos)
            for i in range(n):
                t = i / rate
                # onda pura (sem harmonicos), entrada suave de 20 ms, decaimento lento
                # e saida em zero no fim (sem "estalo")
                env = min(1.0, t / 0.02) * math.exp(-t * 7) * min(1.0, (n - i) / (rate * 0.03))
                samples[offset + i] += math.sin(2 * math.pi * freq * t) * env
        peak = max(abs(s) for s in samples) or 1
        frames = b"".join(struct.pack("<h", int(s / peak * SOUND_VOLUME * 32767)) for s in samples)
        with wave.open(path, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(frames)


def play_sound(kind):
    try:
        import winsound
        ensure_sounds()
        winsound.PlaySound(sound_path(kind),
                           winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


# ---------------------------------------------------------------- janelas dos terminais
_k32 = ctypes.windll.kernel32
_u32 = ctypes.windll.user32
_k32.GetConsoleWindow.restype = ctypes.c_void_p
_u32.GetAncestor.restype = ctypes.c_void_p
_u32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
_u32.GetForegroundWindow.restype = ctypes.c_void_p
_u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
_u32.IsIconic.argtypes = [ctypes.c_void_p]
_u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
_u32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
_u32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]


def clean_title(t):
    """Remove o spinner animado (◐ ◑ ✳ ...) que o Claude Code poe no inicio do titulo."""
    t = (t or "").strip()
    while t and not t[0].isalnum():
        t = t[1:].lstrip()
    return t


def window_text(hwnd, cls=False):
    b = ctypes.create_unicode_buffer(512)
    (_u32.GetClassNameW if cls else _u32.GetWindowTextW)(hwnd, b, 512)
    return b.value


def console_info(pid):
    """(janela principal, titulo da aba) do terminal onde o processo do Claude roda."""
    _k32.FreeConsole()  # o app roda sem console (pythonw); garante que da para anexar
    if not _k32.AttachConsole(int(pid)):
        return None, ""
    try:
        hwnd = _k32.GetConsoleWindow()
        b = ctypes.create_unicode_buffer(512)
        _k32.GetConsoleTitleW(b, 512)
        title = b.value
    finally:
        _k32.FreeConsole()
    # no Windows Terminal a janela do console e uma "pseudo janela"; a dona dela e a janela real
    root = _u32.GetAncestor(hwnd, 3) if hwnd else None  # GA_ROOTOWNER
    return root or hwnd, title


UIA_SELECT_TAB = r"""
param([long]$hwnd, [string]$want)
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
function Clean([string]$t) { return ($t -replace '^[^\p{L}\p{N}]+', '').Trim() }
$w = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwnd)
$c = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::TabItem)
foreach ($tab in $w.FindAll([Windows.Automation.TreeScope]::Descendants, $c)) {
  if ((Clean $tab.Current.Name) -eq $want) {
    $tab.GetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern).Select(); break
  }
}
"""


def bring_to_front(hwnd):
    if _u32.IsIconic(hwnd):
        _u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # truque do Alt: libera o SetForegroundWindow para um app em segundo plano
    _u32.keybd_event(0x12, 0, 0, 0)
    _u32.keybd_event(0x12, 0, 2, 0)
    _u32.SetForegroundWindow(hwnd)


def focus_terminal(pid):
    hwnd, title = console_info(pid)
    if not hwnd:
        return False
    bring_to_front(hwnd)
    want = clean_title(title)
    if want and window_text(hwnd, cls=True) == "CASCADIA_HOSTING_WINDOW_CLASS":
        # Windows Terminal: seleciona a aba certa via UI Automation (em segundo plano)
        def select_tab():
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            f"& {{ {UIA_SELECT_TAB} }} {int(hwnd)} '{want.replace(chr(39), chr(39) * 2)}'"],
                           creationflags=0x08000000)
        threading.Thread(target=select_tab, daemon=True).start()
    return True


_u32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
_u32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_u32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
_u32.GetWindowThreadProcessId.argtypes =[ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
                 "TopLevelWindowForOverflowXamlIsland", "Windows.UI.Core.CoreWindow", "Progman", "WorkerW"}


def user_foreground():
    """Janela ativa, ignorando a barra de tarefas/bandeja e as janelas do proprio app.
    (Ao clicar no icone a barra vira a janela ativa; precisamos saber qual era antes.)"""
    hwnd = _u32.GetForegroundWindow()
    if not hwnd or window_text(hwnd, cls=True) in SHELL_CLASSES:
        return None
    pid = ctypes.c_ulong()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    return hwnd


def terminal_is_visible(pid):
    """True se a aba desse terminal e a que esta na frente agora (para nao notificar a toa)."""
    hwnd, title = console_info(pid)
    if not hwnd or _u32.GetForegroundWindow() != hwnd:
        return False
    return clean_title(window_text(hwnd)) == clean_title(title)


# ---------------------------------------------------------------- icones
_icon_cache = {}
S = SIZE * 4  # supersampling para bordas suaves
PAD = 10
BOX = (PAD, PAD, S - PAD, S - PAD)
CHECK = [(S * .27, S * .52), (S * .43, S * .68), (S * .74, S * .34)]


def _finish(img):
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def _mono_from_mask(mask, color):
    img = Image.new("RGBA", (S, S), (*color, 0))
    img.putalpha(mask)
    return _finish(img)


def draw_status_icon(status, number, frame, scheme, show_number):
    """scheme ja efetivo: color | white | black."""
    key = (status, number, frame if status == "running" else 0, scheme, show_number)
    if key in _icon_cache:
        return _icon_cache[key]
    start = frame * (360 / FRAMES)
    r = S * .21
    cx = cy = S - r - 2

    if scheme == "color":
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if status == "running":
            d.ellipse(BOX, outline=(*ORANGE, 70), width=30)
            d.arc(BOX, start, start + 260, fill=ORANGE, width=30)
            if show_number:
                d.text((S / 2, S / 2), str(number), font=font(int(S * .5)), fill="white", anchor="mm")
        else:
            d.ellipse(BOX, fill=GREEN if status == "done" else AMBER)
            if status == "done":
                d.line(CHECK, fill="white", width=26, joint="curve")
            else:
                d.text((S / 2, S / 2), "!", font=font(int(S * .62)), fill="white", anchor="mm")
            if show_number:
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(30, 31, 34), outline="white", width=8)
                d.text((cx, cy + 2), str(number), font=font(int(r * 1.5)), fill="white", anchor="mm")
        out = _finish(img)
    else:
        # monocromatico: desenha uma mascara e pinta com uma unica cor (recortes = transparente)
        mask = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(mask)
        if status == "running":
            d.ellipse(BOX, outline=80, width=30)
            d.arc(BOX, start, start + 260, fill=255, width=30)
            if show_number:
                d.text((S / 2, S / 2), str(number), font=font(int(S * .5)), fill=255, anchor="mm")
        else:
            d.ellipse(BOX, fill=255)
            if status == "done":
                d.line(CHECK, fill=0, width=26, joint="curve")
            else:
                d.text((S / 2, S / 2), "!", font=font(int(S * .62)), fill=0, anchor="mm")
            if show_number:
                g = 12
                d.ellipse((cx - r - g, cy - r - g, cx + r + g, cy + r + g), fill=0)
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
                d.text((cx, cy + 2), str(number), font=font(int(r * 1.5)), fill=0, anchor="mm")
        out = _mono_from_mask(mask, WHITE if scheme == "white" else BLACK)
    _icon_cache[key] = out
    return out


def center_text(d, txt, f, fill):
    """Centraliza pelo contorno real dos caracteres (a ancora 'mm' da fonte fica deslocada nos digitos)."""
    l, t, r, b = d.textbbox((0, 0), txt, font=f, anchor="lt")
    d.text(((S - (r - l)) / 2 - l, (S - (b - t)) / 2 - t), txt, font=f, fill=fill, anchor="lt")


RING_W = 20  # espessura do anel (em 256px; antes 34)


def draw_usage_icon(used_pct, scheme):
    pad = 12
    box = (pad, pad, S - pad, S - pad)
    used = None if used_pct is None else max(0.0, min(100.0, used_pct))
    txt = "?" if used is None else f"{used:.0f}"
    f = font(int(S * (.5 if used is None else .44 if len(txt) < 3 else .34)))
    if scheme == "color":
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse(box, outline=(*GRAY, 110), width=RING_W)
        if used:
            color = GREEN if used < 50 else AMBER if used < 80 else RED
            d.arc(box, -90, -90 + 360 * used / 100, fill=color, width=RING_W)
        center_text(d, txt, f, "white")
        return _finish(img)
    mask = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse(box, outline=80, width=RING_W)
    if used:
        d.arc(box, -90, -90 + 360 * used / 100, fill=255, width=RING_W)
    center_text(d, txt, f, 255)
    return _mono_from_mask(mask, WHITE if scheme == "white" else BLACK)


# ---------------------------------------------------------------- coleta de dados
STATUS_TXT = {"running": "Executando", "done": "Concluído", "waiting": "Aguardando você"}


def collect():
    """Retorna (lista de sessoes ordenadas, limites)."""
    sessions = {}
    # 1) registro interno do Claude Code: pid, nome, status busy/idle
    for p in glob.glob(os.path.join(SESSIONS_DIR, "*.json")):
        info = read_json(p)
        if not info or not info.get("sessionId") or not pid_alive(info.get("pid", 0)):
            continue
        if info.get("kind") not in (None, "interactive"):
            continue
        sid = info["sessionId"]
        sessions[sid] = {
            "sid": sid,
            "pid": info.get("pid"),
            "name": info.get("name") or "",
            "cwd": info.get("cwd") or "",
            "started": info.get("startedAt", 0),
            "status": "running" if info.get("status") == "busy" else "done",
            "status_t": (info.get("statusUpdatedAt") or 0) / 1000,
        }
        sessions[sid]["since"] = sessions[sid]["status_t"]
    # 2) estado gravado pelos hooks (mais preciso: inclui "aguardando voce")
    for p in glob.glob(os.path.join(STATE_DIR, "*.json")):
        base = os.path.basename(p)
        if base.startswith("_") or base.endswith(".usage.json"):
            continue
        st = read_json(p)
        if not st:
            continue
        sid = st.get("session_id")
        if sid not in sessions:
            if time.time() - st.get("updated", 0) > 6 * 3600:
                try:
                    os.remove(p)
                except OSError:
                    pass
            continue  # processo encerrado
        s = sessions[sid]
        s["last_prompt"] = st.get("last_prompt", "")
        s["transcript"] = st.get("transcript_path")
        if st.get("updated", 0) >= s.get("status_t", 0) - 1:
            hook_status = st.get("status", s.get("status", "done"))
            if hook_status != s.get("status") or st.get("since"):
                s["since"] = st.get("since") or st.get("updated", 0)
            s["status"] = hook_status
    # 3) contexto de cada sessao
    for sid, s in sessions.items():
        u = read_json(os.path.join(STATE_DIR, f"{sid}.usage.json")) or {}
        cw = u.get("context_window") or {}
        size = cw.get("context_window_size") or 200_000
        pct = cw.get("used_percentage")
        tokens = None
        cu = cw.get("current_usage") or {}
        if cu:
            tokens = (cu.get("input_tokens", 0) + cu.get("cache_read_input_tokens", 0)
                      + cu.get("cache_creation_input_tokens", 0))
        if pct is None:
            tp = s.get("transcript") or u.get("transcript_path")
            if not tp and s.get("cwd"):
                slug = "".join(c if c.isalnum() else "-" for c in s["cwd"])
                tp = os.path.join(PROJECTS_DIR, slug, f"{sid}.jsonl")
            if tp:
                tokens = transcript_context(tp)
                if tokens is not None:
                    pct = 100 * tokens / size
        s["ctx_pct"], s["ctx_tokens"], s["ctx_size"] = pct, tokens, size
        s["model"] = u.get("model")
    ordered = sorted(sessions.values(), key=lambda x: x.get("started", 0))
    for i, s in enumerate(ordered, 1):
        s["n"] = i
    limits = (read_json(os.path.join(STATE_DIR, "_limits.json")) or {}).get("rate_limits") or {}
    return ordered, limits


def fmt_since(t):
    if not t:
        return ""
    d = time.time() - t
    if d < 60:
        return "agora"
    if d < 3600:
        return f"há {int(d // 60)} min"
    return f"há {int(d // 3600)}h{int(d % 3600 // 60):02d}"


def status_line(s):
    txt = STATUS_TXT.get(s.get("status"), "?")
    since = fmt_since(s.get("since"))
    return f"{txt} {since}" if since else txt


def toast_text(s, status):
    name = s.get("name") or os.path.basename(s.get("cwd", "").rstrip("\\/")) or f"Terminal {s['n']}"
    if len(name) > 28:
        name = name[:27] + "…"
    return f"{name} está pronto" if status == "done" else f"{name} precisa de você"


def tooltip_for(s):
    folder = os.path.basename(s.get("cwd", "").rstrip("\\/")) or s.get("cwd", "")
    lines = [f"Terminal {s['n']} · {s.get('name') or folder}",
             status_line(s)]
    if s.get("ctx_pct") is not None:
        lines[1] += f" · contexto {s['ctx_pct']:.0f}%"
    lines.append(f"📁 {folder}")
    if s.get("last_prompt"):
        lines.append(f"“{s['last_prompt'][:45]}”")
    return "\n".join(lines)[:127]


# ---------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_config()
        self.root = tk.Tk()
        self.root.withdraw()
        self.q = queue.Queue()
        self.icons = {}  # sid -> pystray.Icon
        self.usage_icon = None
        self.order = []  # ordem de criacao dos icones ("usage" ou session_id) = ordem na bandeja
        self.sessions, self.limits = [], {}
        self.frame = 0
        self.popup = None
        self.last_collect = 0
        self.prev_status = None
        self.last_notified = {}
        self.last_fg = None  # ultima janela ativa antes de clicar na bandeja
        self.toasts = []
        self.scheme = effective_scheme(self.cfg["scheme"])

    # --- menu de configuracoes (roda na thread do icone; so mexe em cfg e avisa a main) ---
    def set_opt(self, key, value):
        def action(icon=None, item=None):
            if key in ("show_usage", "show_terminals") and not value:
                other = "show_terminals" if key == "show_usage" else "show_usage"
                if not self.cfg[other]:
                    return  # pelo menos um tipo de icone precisa ficar visivel
            self.cfg[key] = value
            save_config(self.cfg)
            self.q.put("reconfigure")
        return action

    def toggle_opt(self, key):
        return lambda icon, item: self.set_opt(key, not self.cfg[key])()

    def menu(self, sid=None):
        Item, Menu = pystray.MenuItem, pystray.Menu
        checked = lambda key: (lambda item: bool(self.cfg[key]))
        radio = lambda key, val: Item(SCHEMES.get(val, val) if key == "scheme" else val,
                                      self.set_opt(key, val),
                                      checked=lambda item: self.cfg[key] == val, radio=True)
        # icone de terminal: clique = ir para o terminal; anel: clique = painel de uso
        top = ([Item("Ir para o terminal", lambda icon, item: self.q.put(("focus", sid)), default=True),
                Item("Mostrar uso", lambda icon, item: self.q.put("popup"))] if sid else
               [Item("Mostrar uso", lambda icon, item: self.q.put("popup"), default=True)])
        return Menu(
            *top,
            Menu.SEPARATOR,
            Item("Ícones visíveis", Menu(
                Item("Uso geral (anel)", self.toggle_opt("show_usage"), checked=checked("show_usage"),
                     enabled=lambda item: not (self.cfg["show_usage"] and not self.cfg["show_terminals"])),
                Item("Terminais", self.toggle_opt("show_terminals"), checked=checked("show_terminals"),
                     enabled=lambda item: not (self.cfg["show_terminals"] and not self.cfg["show_usage"])),
                Menu.SEPARATOR,
                Item("Número do terminal no ícone", self.toggle_opt("show_numbers"),
                     checked=checked("show_numbers")),
            )),
            Item("Esquema de cores", Menu(*(radio("scheme", k) for k in SCHEMES))),
            Item("Anel de uso mostra", Menu(
                Item("Sessão atual (5h)", self.set_opt("usage_metric", "five_hour"),
                     checked=lambda item: self.cfg["usage_metric"] == "five_hour", radio=True),
                Item("Limite semanal", self.set_opt("usage_metric", "seven_day"),
                     checked=lambda item: self.cfg["usage_metric"] == "seven_day", radio=True),
            )),
            Item("Clicar de novo no terminal minimiza", self.toggle_opt("click_minimizes"),
                 checked=checked("click_minimizes")),
            Item("Notificação ao concluir", Menu(
                Item("Discreta (mini)", self.set_opt("notify", "mini"),
                     checked=lambda item: self.cfg["notify"] == "mini", radio=True),
                Item("Padrão do Windows", self.set_opt("notify", "windows"),
                     checked=lambda item: self.cfg["notify"] == "windows", radio=True),
                Item("Desligada", self.set_opt("notify", "off"),
                     checked=lambda item: self.cfg["notify"] == "off", radio=True),
                Menu.SEPARATOR,
                Item("Testar notificação", lambda icon, item: self.q.put("test_toast")),
            )),
            Item("Som", Menu(
                Item("Quando um terminal fica pronto", self.toggle_opt("sound_done"),
                     checked=checked("sound_done")),
                Item("Quando um terminal precisa de você", self.toggle_opt("sound_waiting"),
                     checked=checked("sound_waiting")),
                Menu.SEPARATOR,
                Item("Ouvir som de pronto", lambda icon, item: play_sound("done")),
                Item("Ouvir som de permissão", lambda icon, item: play_sound("waiting")),
            )),
            Item("Iniciar com o Windows", lambda icon, item: self.q.put("startup"),
                 checked=lambda item: os.path.exists(STARTUP_LNK)),
            Menu.SEPARATOR,
            Item("Sair", lambda icon, item: self.q.put("quit")),
        )

    def all_icons(self):
        return list(self.icons.values()) + ([self.usage_icon] if self.usage_icon else [])

    # --- icones -----------------------------------------------------------
    def start_icon(self, name, image, title, sid=None):
        icon = pystray.Icon(name, image, title, self.menu(sid))
        threading.Thread(target=icon.run, daemon=True).start()
        return icon

    def status_img(self, s):
        return draw_status_icon(s["status"], s["n"], self.frame, self.scheme, self.cfg["show_numbers"])

    def sync_icons(self):
        """Mantem a ordem na bandeja: anel de uso junto do relogio e, a esquerda dele,
        Terminal 1, 2, 3... O Windows 11 poe cada icone NOVO a esquerda dos existentes,
        entao a ordem visual e a ordem de criacao: anel primeiro, depois terminais por numero."""
        cfg = self.cfg
        terms = self.sessions if cfg["show_terminals"] else []  # ja ordenados por numero
        # o anel aparece se estiver ligado, ou se nao houver nenhum outro icone (para nao sumir o menu)
        want_usage = cfg["show_usage"] or not terms
        desired = (["usage"] if want_usage else []) + [s["sid"] for s in terms]

        for key in [k for k in self.order if k not in desired]:
            self._stop_icon(key)
        if self.order != desired[:len(self.order)]:
            # ordem quebrada (ex.: anel religado com terminais abertos): recria tudo na ordem certa
            for key in list(self.order):
                self._stop_icon(key)

        by_sid = {s["sid"]: s for s in terms}
        for key in desired:
            if key == "usage":
                img, tip = self.usage_view()
                if self.usage_icon is None:
                    self.usage_icon = self.start_icon("claude-usage", img, tip)
                    self.order.append(key)
                else:
                    self.usage_icon.icon, self.usage_icon.title = img, tip
                continue
            s = by_sid[key]
            img, tip = self.status_img(s), tooltip_for(s)
            icon = self.icons.get(key)
            if icon is None:
                self.icons[key] = self.start_icon(f"claude-{key}", img, tip, key)
                self.order.append(key)
            else:
                if icon.icon is not img:
                    icon.icon = img
                if icon.title != tip:
                    icon.title = tip

    def _stop_icon(self, key):
        icon = self.usage_icon if key == "usage" else self.icons.pop(key, None)
        if key == "usage":
            self.usage_icon = None
        if icon:
            icon.stop()
        if key in self.order:
            self.order.remove(key)

    def usage_view(self):
        cfg = self.cfg
        fh = self.limits.get("five_hour") or {}
        sd = self.limits.get("seven_day") or {}
        metric = sd if cfg["usage_metric"] == "seven_day" else fh
        tip = "Uso do Claude"
        if fh.get("used_percentage") is not None:
            tip += f"\nSessão (5h): {fh['used_percentage']:.0f}% usado · {fmt_reset(fh.get('resets_at'))}"
        if sd.get("used_percentage") is not None:
            tip += f"\nSemanal: {sd['used_percentage']:.0f}% usado"
        if fh.get("used_percentage") is None and sd.get("used_percentage") is None:
            tip += "\n(aguardando a 1ª resposta do Claude)"
        return draw_usage_icon(metric.get("used_percentage"), self.scheme), tip[:127]

    def reconfigure(self):
        self.scheme = effective_scheme(self.cfg["scheme"])
        _icon_cache.clear()
        self.sync_icons()
        for icon in self.all_icons():
            try:
                icon.update_menu()
            except Exception:
                pass
        if self.popup is not None:
            self.render_popup()

    # --- loop principal ---------------------------------------------------
    def tick(self):
        try:
            while True:
                cmd = self.q.get_nowait()
                if cmd == "popup":
                    self.toggle_popup()
                elif cmd == "reconfigure":
                    self.reconfigure()
                elif cmd == "startup":
                    set_startup(not os.path.exists(STARTUP_LNK))
                    self.reconfigure()
                elif cmd == "test_toast":
                    s = self.sessions[0] if self.sessions else {"sid": "", "n": 1, "name": "Terminal"}
                    if self.cfg["notify"] == "windows":
                        (self.icons.get(s["sid"]) or self.usage_icon).notify(
                            toast_text(s, "done"), f"Terminal {s['n']}")
                    else:
                        self.show_toast(s, "done")
                elif isinstance(cmd, tuple) and cmd[0] == "focus":
                    self.focus(cmd[1], toggle=True)
                elif cmd == "quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        fg = user_foreground()
        if fg:
            self.last_fg = fg
        now = time.time()
        if now - self.last_collect > 1.0:
            self.sessions, self.limits = collect()
            self.last_collect = now
            self.check_transitions()
            new_scheme = effective_scheme(self.cfg["scheme"])
            if new_scheme != self.scheme:  # tema do Windows mudou (modo automatico)
                self.reconfigure()
            self.sync_icons()
            if self.popup is not None:
                self.render_popup()
        else:
            self.frame = (self.frame + 1) % FRAMES
            for s in self.sessions:
                if s["status"] == "running" and s["sid"] in self.icons:
                    self.icons[s["sid"]].icon = self.status_img(s)
        self.root.after(110, self.tick)

    # --- foco e notificacoes ------------------------------------------------
    def focus(self, sid, toggle=False):
        """Leva ao terminal. Com toggle (clique no icone): se ele ja era o que estava
        na frente, minimiza em vez disso."""
        s = next((x for x in self.sessions if x["sid"] == sid), None)
        if not s or not s.get("pid"):
            return
        try:
            if toggle and self.cfg["click_minimizes"]:
                hwnd, title = console_info(s["pid"])
                active_tab = clean_title(window_text(hwnd)) if hwnd else ""
                if (hwnd and hwnd == self.last_fg and not _u32.IsIconic(hwnd)
                        and active_tab == clean_title(title)):
                    _u32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
                    self.last_fg = None
                    return
            focus_terminal(s["pid"])
        except Exception:
            pass

    def check_transitions(self):
        """Notifica (e toca o som) quando um terminal conclui ou passa a pedir permissao."""
        prev, self.prev_status = self.prev_status, {s["sid"]: s["status"] for s in self.sessions}
        cfg = self.cfg
        if prev is None or (cfg["notify"] == "off" and not cfg["sound_done"] and not cfg["sound_waiting"]):
            return  # primeira coleta: so registra o estado, nao notifica
        for s in self.sessions:
            before, now = prev.get(s["sid"]), s["status"]
            if before is None or before == now or now == "running":
                continue
            key = (s["sid"], now)
            if time.time() - self.last_notified.get(key, 0) < 60:
                continue  # evita repetir se o status oscilar
            self.last_notified[key] = time.time()
            try:
                if s.get("pid") and terminal_is_visible(s["pid"]):
                    continue  # voce ja esta olhando para esse terminal
            except Exception:
                pass
            # som proprio (a notificacao padrao do Windows ja toca o som dela)
            if cfg["notify"] != "windows" and cfg["sound_done" if now == "done" else "sound_waiting"]:
                play_sound(now)
            if cfg["notify"] == "off":
                continue
            if cfg["notify"] == "mini":
                self.show_toast(s, now)
                continue
            icon = self.icons.get(s["sid"]) or self.usage_icon
            if icon:
                try:
                    icon.notify(toast_text(s, now), f"Terminal {s['n']}")
                except Exception:
                    pass

    # --- notificacao discreta (mini toast) ----------------------------------
    def show_toast(self, s, status):
        light = self.scheme == "black" or (self.scheme == "color" and windows_light_taskbar())
        t = POPUP_THEMES["light" if light else "dark"]
        scale = self.root.winfo_fpixels("1i") / 96  # app e DPI-aware: imagens precisam de escala manual
        w = tk.Toplevel(self.root)
        w.withdraw()  # so aparece depois de marcada como "nao ativar" (nao rouba o foco)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.0)
        w.configure(bg=t["bg"], highlightthickness=1, highlightbackground=t["border"])
        frame = tk.Frame(w, bg=t["bg"], padx=int(10 * scale), pady=int(6 * scale))
        frame.pack()
        sz = int(20 * scale)
        img = ImageTk.PhotoImage(draw_status_icon(status, s["n"], 0, self.scheme, self.cfg["show_numbers"])
                                 .resize((sz, sz), Image.LANCZOS), master=w)
        w._img = img  # manter referencia
        ico = tk.Label(frame, image=img, bg=t["bg"])
        ico.pack(side="left")
        txt = tk.Label(frame, text=toast_text(s, status), bg=t["bg"], fg=t["fg"],
                       font=("Segoe UI", 10), padx=int(6 * scale))
        txt.pack(side="left")
        for widget in (w, frame, ico, txt):
            widget.bind("<Button-1>", lambda e, sid=s["sid"]: (self.close_toast(w), self.focus(sid)))
            widget.configure(cursor="hand2")
        w.update_idletasks()
        hwnd = w._hwnd = int(w.wm_frame(), 16)
        ex = _u32.GetWindowLongPtrW(hwnd, -20)  # GWL_EXSTYLE
        _u32.SetWindowLongPtrW(hwnd, -20, ex | 0x08000000 | 0x80)  # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        try:  # cantos arredondados do Windows 11
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
        except Exception:
            pass
        self.toasts.append(w)
        self.layout_toasts()
        # o deiconify do Tk as vezes ativa a janela (rouba o foco de quem esta digitando);
        # SW_SHOWNOACTIVATE exibe sem ativar
        w._prev_fg = _u32.GetForegroundWindow()
        _u32.ShowWindow(hwnd, 4)
        self._give_focus_back(w)
        self._fade(w, 0.0, +0.12)
        w.after(10000 if status == "waiting" else 5000, lambda: self._fade(w, 0.96, -0.08))

    def _give_focus_back(self, w):
        """Rede de seguranca: a 1a janela que um processo exibe pode ser ativada pelo Windows
        mesmo com 'nao ativar'. Se a notificacao pegou o foco, devolve para quem tinha."""
        if w in self.toasts and w._prev_fg and _u32.GetForegroundWindow() == w._hwnd:
            _u32.SetForegroundWindow(w._prev_fg)

    def _fade(self, w, alpha, step):
        if w not in self.toasts:
            return
        if step > 0:
            self._give_focus_back(w)
        alpha = max(0.0, min(0.96, alpha + step))
        w.attributes("-alpha", alpha)
        if step < 0 and alpha <= 0:
            self.close_toast(w)
        elif 0 < alpha < 0.96:
            w.after(16, lambda: self._fade(w, alpha, step))

    def close_toast(self, w):
        if w in self.toasts:
            self.toasts.remove(w)
            w.destroy()
            self.layout_toasts()

    def layout_toasts(self):
        """Empilha as notificacoes no canto inferior direito, acima da bandeja."""
        rect = ctypes.wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
        gap = int(8 * self.root.winfo_fpixels("1i") / 96)
        y = rect.bottom - gap
        for w in reversed(self.toasts):
            w.update_idletasks()
            width, height = w.winfo_reqwidth(), w.winfo_reqheight()
            y -= height
            # SetWindowPos em vez de geometry(): a janela foi exibida fora do controle do Tk
            _u32.SetWindowPos(w._hwnd, -1, rect.right - width - gap, y, width, height,
                              0x0010)  # HWND_TOPMOST, SWP_NOACTIVATE
            y -= gap

    def quit(self):
        for icon in self.all_icons():
            icon.stop()
        self.root.destroy()

    # --- painel -----------------------------------------------------------
    def toggle_popup(self):
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.bind("<Escape>", lambda e: self.toggle_popup())
        w.bind("<FocusOut>", lambda e: self.root.after(150, self._close_if_unfocused))
        self.popup = w
        self._popup_key = None  # painel novo: precisa montar
        self.render_popup()
        w.focus_force()

    def _close_if_unfocused(self):
        if self.popup is not None and self.popup.focus_get() is None:
            self.popup.destroy()
            self.popup = None

    def pct_color(self, p, t):
        if self.scheme != "color":
            return t["fg"]
        if p is None:
            return "#6e7681"
        return "#3fb950" if p < 50 else "#e3b341" if p < 80 else "#f85149"

    BAR_W = 300

    def render_popup(self):
        """Monta o painel so quando a estrutura muda; no resto do tempo so atualiza valores
        no lugar (recriar os widgets a cada segundo era o que fazia o painel piscar)."""
        light = self.scheme == "black" or (self.scheme == "color" and windows_light_taskbar())
        t = POPUP_THEMES["light" if light else "dark"]
        key = (light, self.scheme, tuple(s["sid"] for s in self.sessions))
        if key != self._popup_key:
            self._build_popup(t)
            self._popup_key = key
        self._update_popup(t)
        self._place_popup()

    def _build_popup(self, t):
        w = self.popup
        w.configure(bg=t["bg"], highlightthickness=1, highlightbackground=t["border"])
        for child in w.winfo_children():
            child.destroy()
        body = tk.Frame(w, bg=t["bg"], padx=18, pady=14)
        body.pack(fill="both")

        def label(text="", size=10, color=None, bold=False, pady=0, parent=None):
            lbl = tk.Label(parent or body, text=text, bg=t["bg"], fg=color or t["fg"], justify="left",
                           font=("Segoe UI", size, "bold" if bold else "normal"))
            lbl.pack(anchor="w", pady=pady)
            return lbl

        def bar():
            c = tk.Canvas(body, width=self.BAR_W, height=8, bg=t["bg"], highlightthickness=0)
            c.create_rectangle(0, 0, self.BAR_W, 8, fill=t["track"], outline="")
            c.create_rectangle(0, 0, 0, 8, fill=t["track"], outline="", tags="fill")
            c.pack(anchor="w", pady=(4, 2))
            return c

        self.pw = {"limits": [], "rows": {}}
        label("Uso do Claude", 13, bold=True, pady=(0, 8))
        for title in ("Sessão atual (5h)", "Limite semanal"):
            label(title, 10, bold=True)
            self.pw["limits"].append((bar(), label(size=9, color=t["muted"], pady=(0, 8))))

        label("Janela de contexto", 10, bold=True, pady=(6, 2))
        if not self.sessions:
            label("Nenhum terminal do Claude Code aberto.", 9, t["muted"])
        for s in self.sessions:
            row = tk.Frame(body, bg=t["bg"])
            row.pack(anchor="w", fill="x", pady=(6, 0))
            glyph = tk.Label(row, bg=t["bg"], font=("Segoe UI", 11, "bold"), width=2)
            glyph.pack(side="left")
            name = tk.Label(row, bg=t["bg"], fg=t["fg"], font=("Segoe UI", 10, "underline"), cursor="hand2")
            name.pack(side="left")
            # clicar no nome leva ao terminal
            name.bind("<Button-1>", lambda e, sid=s["sid"]: (self.toggle_popup(), self.focus(sid)))
            self.pw["rows"][s["sid"]] = (glyph, name, bar(), label(size=9, color=t["muted"]))

        tk.Label(body, text="Esc ou clique fora para fechar · clique direito no ícone = opções",
                 bg=t["bg"], fg=t["hint"], font=("Segoe UI", 8)).pack(anchor="e", pady=(10, 0))
        self._popup_size = None

    @staticmethod
    def _set(widget, **kw):
        """So reconfigura o que mudou (evita redesenhos desnecessarios)."""
        changed = {k: v for k, v in kw.items() if str(widget.cget(k)) != str(v)}
        if changed:
            widget.configure(**changed)

    def _set_bar(self, c, pct, t):
        w = self.BAR_W * min(pct or 0, 100) / 100
        c.coords("fill", 0, 0, w, 8)
        c.itemconfigure("fill", fill=self.pct_color(pct, t) if pct else t["track"])

    def _update_popup(self, t):
        fh = self.limits.get("five_hour") or {}
        sd = self.limits.get("seven_day") or {}
        for (c, lbl), data, long in zip(self.pw["limits"], (fh, sd), (False, True)):
            p = data.get("used_percentage")
            self._set_bar(c, p, t)
            self._set(lbl, text=(f"{p:.0f}% usado · {fmt_reset(data.get('resets_at'), long)}" if p is not None
                                 else "sem dados ainda (envie uma mensagem em algum terminal)"))
        mono = self.scheme != "color"
        glyphs = {"running": ("⟳", t["fg"] if mono else "#d97757"),
                  "done": ("✔", t["fg"] if mono else "#3fb950"),
                  "waiting": ("!", t["fg"] if mono else "#e3b341")}
        for s in self.sessions:
            glyph, name, c, info = self.pw["rows"][s["sid"]]
            g, gc = glyphs.get(s["status"], ("?", t["muted"]))
            self._set(glyph, text=g, fg=gc)
            folder = os.path.basename(s.get("cwd", "").rstrip("\\/"))
            self._set(name, text=f"Terminal {s['n']} · {s.get('name') or folder}")
            p = s.get("ctx_pct")
            self._set_bar(c, p, t)
            if p is not None:
                extra = (f" · {fmt_tokens(s['ctx_tokens'])}/{fmt_tokens(s['ctx_size'])}"
                         if s.get("ctx_tokens") is not None else "")
                self._set(info, text=f"{p:.0f}% do contexto{extra} · {status_line(s)}")
            else:
                self._set(info, text=f"sem dados ainda · {status_line(s)}")

    def _place_popup(self):
        """Posiciona acima da bandeja; so mexe na janela se o tamanho mudou."""
        w = self.popup
        w.update_idletasks()
        size = (w.winfo_reqwidth(), w.winfo_reqheight())
        if size == self._popup_size:
            return
        self._popup_size = size
        rect = ctypes.wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
        w.geometry(f"+{rect.right - size[0] - 12}+{rect.bottom - size[1] - 12}")

    def run(self):
        self.root.after(0, self.tick)
        self.root.mainloop()


def single_instance():
    ctypes.windll.kernel32.CreateMutexW(None, False, "ClaudeTray_single_instance")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    if not single_instance():
        sys.exit(0)
    os.makedirs(STATE_DIR, exist_ok=True)
    try:
        ensure_sounds()
    except Exception:
        pass
    App().run()
