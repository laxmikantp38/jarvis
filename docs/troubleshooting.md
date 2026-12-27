# Troubleshooting

Start with `python run.py --check` (use the project's own Python: `.venv\Scripts\python.exe` on Windows,
`.venv/bin/python` elsewhere). It lists what works on this computer and starts nothing.

## The voice

| What happens | Likely reason | What to do |
|---|---|---|
| It never reacts to its name | The mic is muted, silent, or the wrong one | Look at **Mic** in the top bar. Settings > Voice has the device picker and a level test: the bar must move when you speak |
| "The microphone is on but no sound is coming in" | A mute switch, a loose plug, or a USB adapter with no microphone in it | Check the switch and the plug, or pick another device |
| "Model not installed" | The wake word model was not downloaded | Go online and run `python run.py --setup-only` |
| It reacts to only some calls | The sensitivity does not suit your voice or room | Mute or quit the voice, run `python run.py voice-test`, then set the suggested sensitivity |
| It wakes by itself | Too sensitive, or a TV says a similar word | Lower that name's sensitivity in Settings > Voice |
| It answers its own voice, or cannot be interrupted | Echo cancellation is missing, or needs tuning here | Mute the voice and run `python run.py voice-test --echo`. Until it is right, set interruption to off |
| It wakes, then says the connection was lost | No internet, or the live voice service's free limit is used up | Try again later; chat still works |
| It treats you as an unknown speaker | A cold, noise, a short sentence, or another microphone | Settings > People and voices > Test. Enrol again in a quiet room |

## The team

| What happens | Likely reason | What to do |
|---|---|---|
| Answers are slow | The first models in the list do not answer | AI Control Center: test the models. "Retired by the provider" offers a replacement |
| "No model available" | Every model on that member's list failed | Test each one; check the provider's key and free limit |
| Nothing is posted or sent on Telegram | This computer is on **standby**, or the system is off | Look at **Computer** and **System** in the top bar |

## Computer commands

| What happens | Likely reason | What to do |
|---|---|---|
| "Computer control is switched off" | The switch, the emergency stop, or standby | Desktop Control page, then **System** in the top bar |
| Status **unverified** | It asked, but could not see the result | Look at the screen; it will not repeat the action by itself |
| Music does not start | An advertisement, a YouTube check, or a slow page | Wait for the advertisement; solve a check by hand in the assistant's browser window |
| It asks for approval | The action could run a program, change or send something | Approve or refuse it in the app or on Telegram |

## Several computers

| What happens | Likely reason | What to do |
|---|---|---|
| Two copies compete for Telegram | One of them is an older version, which never steps down | Quit the old one, update it, start it again |
| "Offline" although it is on | Tailscale is stopped on one of them, or the assistant is not running there | Connect Tailscale on both |
| Pairing fails | The code is older than 5 minutes, or 5 wrong tries | Make a new code. If it still fails, the main computer's firewall may block the port for the Tailscale network |
| The other computer never answers its name | The main computer is off, or the network is slow | Take over on that computer, or use its Talk button |

See [several-computers.md](several-computers.md).

## Starting and stopping

- **Stop everything at once:** Emergency Stop in the top bar. Cancelled work does not resume. Switch it on
  again from **System**.
- **The window is blank or says "Starting…":** the service is not running yet. Wait a minute, then look in the
  logs ([deployment.md](deployment.md#logs)).
- **A database error after an update:** restore as described in [backup-and-recovery.md](backup-and-recovery.md).
