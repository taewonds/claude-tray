# Claude Tray

**Windows tray icons for your [Claude Code](https://claude.com/claude-code) terminals.** See at a glance which terminal is working, which one is done and which one needs you, plus your Claude usage, without switching windows.

> Unofficial community project, not affiliated with Anthropic. · Projeto da comunidade, não oficial.
>
> 🇧🇷 [Leia em português](#português)

![tray icons](docs/icons.png)

## Features

- **One tray icon per terminal**
  - spinning ring: Claude is working
  - ✔: done
  - **!**: waiting for you (permission prompt)
  - The small number is the terminal number (order in which they were opened).
- **Hover** shows the session name, the status and how long it has been in it ("Running · 4 min"), the context usage and your last prompt.
- **Click** a terminal icon to bring that terminal to the front. It even selects the right Windows Terminal tab. Click again to minimize it.
- **Usage ring**: how much of the current 5-hour session (or the weekly limit) you have used.
- **Usage panel**: shows the session and weekly limits with reset times, and the context window of each terminal.
- **Discreet notification** when a terminal finishes or needs you. It is a small pill above the tray and it never steals focus. The standard Windows notification is also available.
- **Soft sound cue**: a gentle two-note chime when a terminal is ready, and a lower double tone when it needs you. Each one can be turned on or off.
- **Tidy tray order**: the usage ring sits next to the clock, and terminals 1, 2, 3… line up to its left.
- **Customizable** from the right-click menu:
  - which icons to show
  - color scheme (colorful, white, black, or automatic to follow the Windows theme)
  - terminal numbers
  - notifications
  - start with Windows

## Requirements

- Windows 10/11
- Python 3.10+ (with `pythonw`, included in the python.org installer)
- Claude Code. Usage limits are shown for Pro/Max subscriptions.

## Install

```powershell
git clone https://github.com/taewonds/claude-tray.git
cd claude-tray
python install.py
```

The installer:

1. installs `pystray` and `Pillow`;
2. adds hooks and a `statusLine` to `~/.claude/settings.json` (a backup is saved as `settings.json.bak-claudetray`; your existing settings are kept);
3. creates a **Claude Tray** Start Menu shortcut and starts the app.

Then **restart your Claude Code terminals**. Windows 11 hides new tray icons behind the **^** arrow. To pin them, go to *Settings → Personalization → Taskbar → Other system tray icons* and turn on Python.

**Uninstall:** `python install.py --uninstall`, then delete the folder.

## How it works

| File | Role |
|---|---|
| `hook.py` | Claude Code hooks (`UserPromptSubmit`, `PostToolUse`, `Notification`, `Stop`, `SessionStart`, `SessionEnd`) write each session's status to `state/` |
| `statusline.py` | Receives Claude Code's status line JSON (context window + rate limits), saves it for the app and prints a short status line in the terminal |
| `tray.py` | The tray app. It reads `state/` and Claude Code's session registry (`~/.claude/sessions`) |

Everything stays on your machine: nothing is sent anywhere.

**Already have a custom statusLine?** The installer keeps yours. To also feed Claude Tray, pipe the same JSON into `statusline.py` from your script, for example in Python: `subprocess.run(["pythonw", "path/to/statusline.py"], input=raw_json)`.

> Note: terminal detection also reads `~/.claude/sessions/*.json`, an internal Claude Code file that may change between versions. The hooks keep working regardless.

---

## Português

**Ícones na bandeja do Windows para os seus terminais do [Claude Code](https://claude.com/claude-code).** Veja de relance qual terminal está trabalhando, qual terminou e qual precisa de você, além do seu uso do Claude, sem trocar de janela.

### Recursos

- **Um ícone por terminal**
  - anel girando: executando
  - ✔: concluído
  - **!**: aguardando você (pedido de permissão)
  - O número pequeno é o número do terminal, pela ordem em que foi aberto.
- **Passar o mouse** mostra o nome da sessão, o status com o tempo ("Executando há 4 min"), o uso de contexto e o seu último prompt.
- **Clicar** traz o terminal para a frente e seleciona a aba certa no Windows Terminal. Clicar de novo minimiza.
- **Anel de uso**: quanto você já usou da sessão atual (5h) ou do limite semanal.
- **Painel de uso**: mostra a sessão (5h) e o limite semanal, com o horário em que reiniciam, e a janela de contexto de cada terminal.
- **Notificação discreta** quando um terminal conclui ou precisa de você. É uma pílula pequena acima da bandeja e não rouba o foco. Também dá para usar a notificação padrão do Windows.
- **Aviso sonoro suave**: duas notas leves quando um terminal fica pronto e um tom grave quando ele precisa de você. Dá para ligar ou desligar cada um.
- **Ícones organizados**: o anel de uso fica junto do relógio, e os terminais 1, 2, 3… ficam à esquerda dele.
- **Personalizável** pelo menu do botão direito:
  - quais ícones mostrar
  - esquema de cores (colorido, branco, preto ou automático, que segue o tema do Windows)
  - números dos terminais
  - notificações
  - iniciar com o Windows

### Instalação

```powershell
git clone https://github.com/taewonds/claude-tray.git
cd claude-tray
python install.py
```

O instalador:

1. instala `pystray` e `Pillow`;
2. adiciona os hooks e a `statusLine` ao `~/.claude/settings.json`. Antes, salva um backup em `settings.json.bak-claudetray` e mantém as suas configurações;
3. cria o atalho **Claude Tray** no Menu Iniciar e abre o app.

Depois, **reabra os terminais do Claude Code**. O Windows 11 esconde ícones novos na seta **^**. Para fixá-los, vá em *Configurações → Personalização → Barra de tarefas → Outros ícones da bandeja do sistema* e ative o Python.

**Desinstalar:** rode `python install.py --uninstall` e depois apague a pasta.

Tudo roda localmente: nenhum dado sai do seu computador.

## License

MIT © taewonds
