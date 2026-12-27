# Setting it up on any computer

Pick the guide for the system: [macOS](mac.md), [Windows](windows.md), [Linux](linux.md). The steps are the
same everywhere; only the commands differ.

1. **Get the code** and open its folder.
2. **Run the setup script.** It can be run again at any time and does only what is missing: `.venv`,
   dependencies, the interface build (when Node.js is installed), `config.toml`, the database, the app
   window and the Telegram call library.
3. **Name it.** Copy `.env.example` to `.env` and set `AOS_OWNER_NAME`; the assistant's own name comes from
   `assistant-names.toml` (one per system), or `ASSISTANT_NAME` in `.env`.
4. **Check `config.toml`.** It belongs to this computer and is never committed. Set `environment = "live"`
   for real use, and check every folder path in it (`[access]`, `[access.repos]`, `[studio]`, `[backup]`).
   A copy brought from another system still has that system's paths.
5. **Add the keys** (below).
6. **Start it**, or add `--autostart` to the setup script to install the app and start at login.
7. **Check it:** http://127.0.0.1:8420 answers, and `run.py --check` shows `ok` on every line.

## Keys

Keys are kept in the system's own key store under the service name `aos`: Keychain on macOS, Credential
Manager on Windows, Secret Service (GNOME Keyring or KWallet) on Linux. Store one with
`python run.py --set-secret <name>`; the input is hidden. The names are in
[SECRETS-INDEX.md](../SECRETS-INDEX.md).

To move them to another computer, carry them privately, store them there, then delete the file. A
long key is kept in pieces (`<name>.part0`, `<name>.part1`, ...) with a marker under its name. Join the
pieces and store the whole value through `KeyringSecretStore().set(name, value)`, which splits it again.

## What each system uses

The code is in `src/aos/platforms/<system>/`. Every folder has the same modules:

| Module | What it does | macOS | Windows | Linux |
|---|---|---|---|---|
| `startup` | Start at login, restart after a crash | LaunchAgent | Startup-folder script | Autostart entry |
| `app_install` | App icon, menu entry, open at login | `.app` + LaunchAgent | Shortcuts | `.desktop` entries |
| `window` | Icon, name and zoom of the app window | WebKit | WebView2 | Icon only; page stays at 100% |
| `machine`: scripts | `system.powershell` tool | zsh | PowerShell | bash |
| `machine`: power | Lock, sleep, restart, shut down | pmset, System Events | shutdown.exe, rundll32 | systemctl, shutdown |
| `machine`: notify | On-screen notification | osascript | Balloon tip | notify-send |
| `machine`: clipboard | Read and write | pbcopy, pbpaste | PowerShell | wl-clipboard, xclip or xsel |
| `machine`: idle time | Is the owner at the desk | ioreg | GetLastInputInfo | xprintidle |
| `desktop` | Open and control app windows | osascript | Win32, UI Automation | wmctrl, xdotool |
| `calls` | Real Telegram calls | Direct on Apple Silicon with macOS 14+; through Linux otherwise | Direct | Direct |
| `lock`, `shutdown` | One app window; clean stop at shutdown | flock; SIGTERM | msvcrt; console events | flock; SIGTERM |

The tool is called `system.powershell` everywhere, because approvals and permissions refer to that name. The
model is told which language this computer runs.

**Not equal yet:** snapping windows, clicking a named button and reading another app's window work fully only
on Windows. macOS cannot do those three, and Linux cannot click or read.

## Adding something that differs per system

1. Add the function to the same module in all three folders, with the same inputs.
2. Call it from shared code with `part("<module>").<function>(...)`.
3. Add its name to `tests/unit/test_platforms.py`.
4. Type-check the other systems from yours: `python -m mypy --platform win32` (or `darwin`, `linux`).

## Tests

`python -m pytest -q` runs everything. As of 2026-12-27 these fail in the committed code, on a Mac, and are not
about the operating system: the eight tests in `test_telegram_webhook.py` that need its fake bot, one more in
the same file, and `test_chiku_api.py::test_jobs_list_shape_and_order`, whose sample date has passed. One more fails now
and then on a busy computer:
`test_persistent_conversation.py::test_a_new_conversation_archives_without_deleting`.
