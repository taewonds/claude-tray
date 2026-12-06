"""Instalador do Claude Tray / Claude Tray installer.

    python install.py              instala dependencias, configura o Claude Code e cria atalho
    python install.py --uninstall  remove a configuracao e o atalho

Faz backup do ~/.claude/settings.json antes de alterar (settings.json.bak-claudetray).
"""
import json
import os
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(os.path.expanduser("~"), ".claude", "settings.json")
START_MENU = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
SHORTCUTS = [os.path.join(START_MENU, "Claude Tray.lnk"),
             os.path.join(START_MENU, "Startup", "Claude Tray.lnk")]

# evento do Claude Code -> argumento do hook.py
HOOKS = {
    "SessionStart": "start",
    "UserPromptSubmit": "running",
    "PostToolUse": "running",
    "Notification": "notify",
    "Stop": "done",
    "SessionEnd": "end",
}


def pythonw():
    """pythonw (sem janela de console: evita a tela piscando a cada hook)."""
    if shutil.which("pythonw"):
        return "pythonw"
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return exe.replace("\\", "/") if os.path.exists(exe) else "python"


def script(name):
    p = os.path.join(BASE, name).replace("\\", "/")
    return f'"{p}"' if " " in p else p


def is_ours(command):
    return isinstance(command, str) and (
        os.path.join(BASE, "hook.py").replace("\\", "/") in command.replace("\\", "/")
        or os.path.join(BASE, "statusline.py").replace("\\", "/") in command.replace("\\", "/"))


def load_settings():
    if not os.path.exists(SETTINGS):
        return {}
    with open(SETTINGS, encoding="utf-8-sig") as f:
        return json.load(f)


def save_settings(data):
    if os.path.exists(SETTINGS):
        shutil.copy2(SETTINGS, SETTINGS + ".bak-claudetray")
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def remove_ours(data):
    hooks = data.get("hooks", {})
    for event in list(hooks):
        groups = []
        for g in hooks[event]:
            g = dict(g)
            g["hooks"] = [h for h in g.get("hooks", []) if not is_ours(h.get("command"))]
            if g["hooks"]:
                groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        data.pop("hooks", None)
    if is_ours((data.get("statusLine") or {}).get("command")):
        del data["statusLine"]
    return data


def shortcut(path, target, args):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
          "$s.TargetPath=$env:TGT;$s.Arguments=$env:ARGS;$s.WorkingDirectory=$env:WD;"
          "$s.IconLocation=$env:ICO;$s.Save()")
    env = dict(os.environ, LNK=path, TGT=target, ARGS=args, WD=BASE, ICO=os.path.join(BASE, "icon.ico"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, check=True)


def stop_running_app():
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' or Name='python.exe'\" | "
          "Where-Object { $_.CommandLine -like ('*' + $env:TRAY + '*') } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   env=dict(os.environ, TRAY=os.path.join(BASE, "tray.py")))


def install():
    if os.name != "nt":
        sys.exit("Claude Tray funciona apenas no Windows. / Claude Tray only runs on Windows.")
    print("1/3 Instalando dependencias / Installing dependencies...")
    subprocess.run([sys.executable, "-m", "pip", "install", "--user", "-q", "-r",
                    os.path.join(BASE, "requirements.txt")], check=True)

    print("2/3 Configurando o Claude Code / Configuring Claude Code...")
    data = remove_ours(load_settings())  # reinstalar nao duplica
    pw = pythonw()
    hooks = data.setdefault("hooks", {})
    for event, arg in HOOKS.items():
        group = {"hooks": [{"type": "command", "command": f"{pw} {script('hook.py')} {arg}"}]}
        if event == "PostToolUse":
            group = {"matcher": "*", **group}
        hooks.setdefault(event, []).append(group)
    current = data.get("statusLine")
    if current:
        print("   ! Voce ja tem uma statusLine; ela foi mantida. O uso de contexto/limites so aparece\n"
              "     se a sua statusLine repassar o JSON para statusline.py (veja o README).\n"
              "   ! You already have a statusLine; it was kept. See README to chain it.")
    else:
        data["statusLine"] = {"type": "command", "command": f"{pw} {script('statusline.py')}"}
    save_settings(data)

    print("3/3 Criando atalho no Menu Iniciar / Creating Start Menu shortcut...")
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(exe):
        exe = sys.executable
    shortcut(SHORTCUTS[0], exe, f'"{os.path.join(BASE, "tray.py")}"')
    subprocess.Popen([exe, os.path.join(BASE, "tray.py")], cwd=BASE)
    print("\nPronto! O Claude Tray esta rodando na bandeja. Reabra os terminais do Claude Code.\n"
          "Done! Claude Tray is running in the tray. Restart your Claude Code terminals.\n"
          "Dica/Tip: Windows 11 esconde icones novos na seta ^ da bandeja; fixe-os em\n"
          "Configuracoes > Personalizacao > Barra de tarefas > Outros icones da bandeja.")


def uninstall():
    stop_running_app()
    if os.path.exists(SETTINGS):
        save_settings(remove_ours(load_settings()))
    for lnk in SHORTCUTS:
        if os.path.exists(lnk):
            os.remove(lnk)
    print("Claude Tray removido. A pasta pode ser apagada. / Claude Tray removed; you can delete this folder.")


if __name__ == "__main__":
    uninstall() if "--uninstall" in sys.argv else install()
