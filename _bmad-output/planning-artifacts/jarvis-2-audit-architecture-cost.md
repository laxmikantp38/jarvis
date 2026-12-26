# JARVIS 2.0: audit, architecture and cost report

Gates 1 and 2 of 5. Date: 2026-12-27. Code audited: `7dfa85f`. **No code was changed.**
Gate 3 (owner approval) is open: see [Decisions needed](#10-decisions-needed-from-the-owner).

How to read the labels: **Measured** = run or counted for this report. **Read** = seen in the code, not run.
**Unverified** = could not be checked here.

## 1. Verdict

The upgrade is feasible on the existing codebase, on a 16 GB PC without a GPU, with no new subscription.
A large part exists already: continuous conversation, agent switching, permissions, desktop tools, Telegram
and the per-system adapters.

Four pieces are really missing: local wake-word detection, browser automation, the identity engine, and
multi-computer routing.

The repeated-calling problem has a clear cause (section 3) and should be fixed first.

## 2. What exists

About 82,000 lines of Python in 598 files, a React interface with 22 pages, SQLite (schema 0036), seven team
members, and one service process bound to this computer only.

| Requirement area | State | What is there | What is missing |
|---|---|---|---|
| Cross-platform base (§3) | **Mostly done** | `src/aos/platforms/{windows,mac,linux}` with the same modules in each | Clicking, reading and snapping windows work fully only on Windows. No Wayland handling. Linux has never been run on a real desktop |
| Always-on voice (§4) | **Partly** | Runs in the service, not the dashboard; starts at login; restarted 30 s after a crash; do-not-disturb, mute, double clap | Wake word is not local. No recovery when a microphone is unplugged. No microphone picker. No noise suppression |
| Continuous conversation (§4) | **Mostly done** | No wake word needed for follow-ups; 30 s idle close; switching member by name mid-talk; recap between talks | Interrupting by voice is off (`barge_in = false`) because there is no echo cancellation |
| Desktop control (§5) | **Partly** | Open, focus, minimise, type, click, read; processes, system info, clipboard, power, screenshots | File organising, duplicates, large files, disk watch |
| Browser control (§5, §6) | **Missing** | Can open a URL | Tabs, search, click, play, verify. The YouTube example cannot be done today |
| Voice reaches the computer | **Weak** | Voice hands every computer task to a team member through a model | A direct, fast path for "open", "close", "play", "pause" |
| Mona (§7) | **Partly, conflicts** | Own persona, voice, memory, wake name | Companion, professional and quiet modes. Today's persona is a formal PA who always says "sir" |
| Voices (§8) | **Done, quota issue** | A voice per member, English and Hinglish | ElevenLabs quota is used up (section 5) |
| Identity (§9, §10) | **Missing** | Nothing for voice or face | All of it |
| AI employees (§11) | **Done** | All seven, each with persona, tools, memory scope and permissions | Shared identity context |
| GHUMR (§12) | **Mostly done** | Catalogue, social, reels, growth reports, read-only store access | Checkout and support monitoring depth not audited here |
| Telegram (§13) | **Done for one computer** | Text, voice notes, calls, approvals | Choosing a target computer |
| Multi-computer (§13) | **Missing** | Tailscale is installed | Device ids, a hub, routing, heartbeat between machines |
| Dashboard (§14) | **Partly** | Settings, approvals, activity, team, on/off | Voice, identity, device and Mona settings pages |
| Permissions (§15) | **Done, strong** | Four levels, approval tied to the exact action, append-only log, no repeats after restart, untrusted-content handling | A few new tools need a level |
| Reliability (§17) | **Mostly done** | Heartbeat, watchdog, crash restart, retry limits, one-copy lock | Microphone, camera and browser health checks |

## 3. Why you have to call it several times

**Measured** from 14 days of this PC's voice logs, 13 to 26 December (counts only).

How it works now: a loudness check cuts out anything that sounds like speech, sends that audio to Groq in the
cloud for a transcript, and looks for the name in the text.

| Finding | Number |
|---|---|
| Sounds the loudness check picked up | 397 |
| Dropped as too short, never checked | 251 (63%); 231 of them under 0.2 s |
| Sent to the cloud for a transcript | 146 |
| Transcripts containing "Jarvis" or "Mona" | 23 |
| Transcripts that look like Whisper inventing text from noise ("subscribe to the channel") | 55 |
| Talks opened by name | 32 |
| Talks opened by double clap | 78 |
| Typical time from wake to a live connection | 4.0 s (1 in 10 took over 26 s) |

Many of the short sounds will be clicks and knocks, not lost calls; the logs cannot tell them apart. The
pattern is still clear:

1. The check is a loudness check, so a short or soft name is lost and noise gets through.
2. Whisper is unreliable on a single short word.
3. After a correct wake there are about 4 seconds before it is really listening, which invites calling again.

**Privacy:** any speech near the microphone is sent to Groq today, not only the name. `debug_audio = true` in
this PC's `config.toml` also writes those transcripts into the log. The new requirement forbids the first;
the second should be switched off once tuning is finished.

## 4. Proof that a local wake word works here

**Measured** on this PC in a throwaway folder, outside the project: sherpa-onnx keyword spotting with a small
English model.

| Test | Jarvis | Mona | False wakes |
|---|---|---|---|
| Clean speech | 24 of 24 | 24 of 24 | 0 of 36 |
| With added noise (10 dB) | 24 of 24 | 24 of 24 | 0 of 36 |

Best of three settings. CPU: 2 to 3% of one core. Memory: about 60 MB more. Model files used: about 6 MB.

**Limits of this proof.** The speech was synthetic, from two American computer voices, with steady artificial
noise and only 36 non-wake sentences. It does not show the result for your voice, an Indian accent, a TV or
music. Phase 2 starts by testing that with your own recordings. Very short names such as "Dev" are likely to
be harder than "Jarvis" and may need "Hey Dev".

## 5. Models, APIs and health

**Measured** from the usage records since 13 December.

| Provider | Answered | Failed | Average time | Recorded cost |
|---|---|---|---|---|
| NVIDIA | 2,498 | 434 | 18.5 s | $0 |
| Groq | 127 | 55 | 2.0 s | $0 |
| Cloudflare | 27 | 29 | 5.6 s | $0 |
| Gemini (text) | 4 | 16 | 69 s | $0 |
| Gemini Live (voice) | connected about 110 times | | | not recorded |

- **Speed:** team work averages 18.5 s on NVIDIA. "Open YouTube" must not go through that path. Simple
  commands need direct code; only planning needs a model.
- **ElevenLabs:** refused 60 times for "quota exceeded". Spoken notes fall back to NVIDIA's voice. The live
  voice is Gemini's and is not affected.
- **NVIDIA vision** was down for hours on 23 December; a Gemini fallback was added then for the reel check only.
- **Telegram:** 4,917 "terminated by other getUpdates request" errors, nearly all on 14, 15 and 17 December.
  Two copies were polling one bot. This is the main argument for the hub design in section 7.
- **Keys:** OpenAI, OpenRouter and Moonshot keys are stored; their credit was not tested. No Anthropic key.

## 6. Hardware and systems

| | This PC (measured) | Consequence |
|---|---|---|
| Processor | Intel i5-6500, 4 cores | Local wake word, voice and face matching are fine. No local language model |
| Memory | 15.9 GB, 5.8 GB free with the assistant off | Load browser, camera and identity only while in use |
| Disk | 31 GB free on C:, 34 GB on D: | Enough; model files must stay small |
| Microphone | USB microphone and Realtek input | Fine |
| Camera | **None found** | Face recognition cannot be built or tested here until one is connected |

### Compatibility matrix

| Capability | Windows | macOS | Linux |
|---|---|---|---|
| Service, start at login, app window | Yes | Yes (built by you; not run by me) | Written, never run on a real desktop |
| Open apps, focus, type | Yes | Yes | X11 only |
| Click and read inside apps | Needs `pywinauto` (not installed) | No, needs Accessibility work | No |
| Local wake word package | Available, tested | Available for Intel and Apple Silicon, untested | Available, untested |
| Echo cancellation package | Available, untested | Available, untested | Available, untested |
| Browser automation | Planned with Playwright, untested | Same | Same |
| Telegram calls | Yes | Direct on Apple Silicon with macOS 14+; otherwise through a small Linux system | Written, untested |

## 7. Proposed architecture

Extend the existing modules. No new folder tree, no second database, no rewrite.

```
 Telegram ──► HUB (one computer, always the same)
              service · team · memory · permissions · database
                 │  Tailscale, signed requests
      ┌──────────┼──────────┐
   Windows      Mac       Linux        each: local wake word, mic, camera,
   agent       agent      agent        browser, desktop tools
```

| Part | Design | Where |
|---|---|---|
| **Wake word** | Local detector replaces loudness plus cloud. No audio leaves the PC before the name is heard. Double clap stays | `voice_app/`, replacing the gate in `wake.py` |
| **After the wake** | Instant sound and light; audio is buffered while connecting, so the first sentence is not lost | `voice_app/engine.py`, `conversation.py` |
| **Echo cancellation** | WebRTC audio processing on the microphone, then voice interruption can be switched on | `voice_app/audio.py` |
| **Audio service** | Stays inside the existing service, which already runs without the dashboard. A separate process would use more memory for little gain | unchanged |
| **Fast commands** | Known commands (open, close, play, pause, search, stop) run directly; everything else goes to the team | new small module beside `app/intake` |
| **Browser** | Its own visible browser window with its own profile. It never takes over your everyday browser session. Loaded only when used | new adapter and `browser.*` tools |
| **Checking results** | Every action returns done, failed or unverified, with evidence, such as the video's position moving | existing tool result type |
| **Mona modes** | Companion, professional, quiet: stored setting, added to her persona. "No repeat" memory for greetings | `domain/team/personas.py`, settings |
| **Identity** | One module. Voice and face templates encrypted, in their own store, key in the system key store. Unknown stays unknown | new `app/identity`, additive tables |
| **Who is speaking or mentioned** | Speaker comes from the voice match; people mentioned come from the text. Never mixed | identity module and conversation context |
| **Many computers** | One hub owns Telegram, the database and publishing. Others are light agents that can only run approved local tools | new agent mode of the same code |
| **Two computers hear one call** | The hub gives the talk to the loudest or last-used computer; the others stay silent | hub |

**Rules kept:** recognition never authorises anything. Paid ads stay off. Nothing is published, sent, refunded or
deployed without your approval. The local web interface stays closed to the network; agents get a separate,
authenticated channel.

## 8. Cost and dependencies

Ready-made packages of the first four exist for Windows, Intel Mac, Apple Silicon and Linux (checked, not
installed into the project).

| Item | Purpose | Licence | Cost |
|---|---|---|---|
| sherpa-onnx | Wake word; also has speaker recognition and speaker separation | Apache (package metadata) | Free |
| pywebrtc-audio | Echo cancellation, noise suppression | To confirm before use | Free |
| Playwright | Browser control | To confirm before use | Free; browser files take disk space |
| OpenCV with YuNet and SFace | Face detection and matching | MIT and Apache 2.0 according to the publisher | Free |
| pywinauto (optional) | Click and read inside Windows apps | To confirm before use | Free |

InsightFace is ruled out: its ready-made models are for non-commercial use only.

| Running cost | Today | After |
|---|---|---|
| Team models | $0 recorded | No planned increase; fast commands reduce model calls |
| Wake word | Groq free tier | None: runs on the PC |
| Live voice (Gemini) | Not recorded | Longer talks mean more use. A third-party guide says this model was free of charge in March 2026; **I could not confirm Google's current price or your key's plan** |
| ElevenLabs | Quota used up | Optional: a paid plan. Not needed for the live voice |
| Camera | None | A USB webcam, only if you want face recognition |

**New subscriptions required: none.**

## 9. What works, what is blocked, and the plan

### Acceptance tests today

| Group | Built already (still needs a recorded test) | Partly | Not built |
|---|---|---|---|
| Voice 1 to 10 | 3, 4, 5, 6, 8, 10 | 1, 2 (unreliable), 7 (off) | 9 |
| Desktop 11 to 19 | 11, 12 | 18 | 13, 14, 15, 16, 17, 19 |
| Mona 20 to 24 | 20, 21 | 22 (personality changes), 24 | 23 |
| Identity 25 to 33 | none | 29 (model only) | 25 to 28, 30 to 33 |
| Security 34 to 38 | 35, 38 | 36 (microphone only) | 34, 37 |
| Cross-platform 39 to 44 | 44 (one computer) | 39, 40, 42 | 41, 43 |
| Performance 45 to 49 | 49 | 45, 46, 47 (figures in this report) | 48 |

### Blocked or needs your access

| Blocked | Needs |
|---|---|
| Wake word tuning for your voice | About 5 minutes of your recordings on this microphone, deleted afterwards |
| Face recognition | A camera |
| Family voice profiles | Each person present and agreeing |
| macOS tests | You running a test script on the Mac |
| Linux tests | A real Ubuntu desktop |
| Multi-computer | Your choice of hub, and Tailscale on each computer |

### Cannot be promised

- 100% wake or recognition accuracy. Real rates will be measured and reported.
- Mac and Linux controlling other apps as fully as Windows. The systems limit it.
- Reliable browser control on every website. Sites change and some block automation.
- Any action on a computer that is switched off or asleep.

### Phases

Your phases, with the order adjusted: your most annoying problem first, and phase 1 shortened because most of
it exists. Each phase ends with its tests, a demonstration and your OK.

| Phase | Content | Size | Done when |
|---|---|---|---|
| **1. Base** | One hub rule, so two copies cannot run together. Capability report per computer. Fix one date-dependent test | Small | A second copy refuses to start as hub |
| **2. Wake word** | Local detection, microphone reconnect and picker, no cloud audio before the name, your-voice tuning | Medium | First-call success and false wakes measured on your voice |
| **3. Conversation** | Instant acknowledgement, no lost first sentence, echo cancellation, interruption, contextual yes, no and stop | Medium | Tests 4 to 8 recorded live |
| **4. Desktop and browser** | Fast commands, browser tools, YouTube flow, file finder | Large | Tests 11 to 19 recorded live |
| **5. Mona** | Three modes, new personality, greetings | Small | Tests 20 to 24 |
| **6. Identity: voice** | Enrolment with consent, encryption, unknown stays unknown, full deletion | Large | Tests 25 to 29, 33, 37 |
| **6b. Identity: face** | Only once a camera is connected | Medium | Tests 30 to 32 |
| **7. Team** | Shared identity context for the members | Small | Test 34 |
| **8. Many computers** | Hub and agents, device choice, Telegram "on my Mac" | Large | Tests 43, 44 |
| **9. Dashboard** | Voice, Mona, identity and device pages; indicators | Medium | Every control works from the page |
| **10. Acceptance** | All 49 tests on each system, documentation | Medium | Evidence report |

### Main risks

| Risk | Answer |
|---|---|
| Voice changes break the current voice | The old gate stays behind a setting until the new one passes |
| Phases touch live GHUMR posting | Publishing code is outside the scope of every phase |
| Biometric data leaks | Own encrypted store, never in memory notes, logs or backups to other places |
| An agent computer is misused | Signed requests, a fixed list of tools, approvals still on the hub |
| 16 GB fills up | Browser, camera and identity load on use and unload after; memory measured in every phase |

## 10. Decisions needed from the owner

| # | Decision | Recommendation |
|---|---|---|
| 1 | Approve the plan and start with phases 1 and 2 | Yes |
| 2 | Which computer is the hub | The one that is on most of the day. Only that one runs Telegram and publishing |
| 3 | Mona's personality. She was set on 2026-12-06 to always say "sir"; the new brief makes her playful and flirtatious | Replace it, with professional mode keeping the current style |
| 4 | Title. The brief says Chief of Staff; today the assistant is CEO, with Kabir as a peer | Change the title only, keep the responsibilities |
| 5 | Browser | A separate assistant browser window, not your everyday one |
| 6 | Face recognition | Leave until a camera is connected |

## 11. How this was checked

- Read the code, specs, settings names and documentation. No secret value was read.
- Counted events in the voice, Telegram and model logs. Rows were counted; conversations are not quoted.
- The assistant was off during the audit, so its running memory and processor use are **not measured**.
- Backend suite run on Windows on `9246cef`: all passed except `test_jobs_list_shape_and_order`, whose sample
  date has passed. The later commits up to `7dfa85f` change Mac files, a shared Mac/Linux file, documentation
  and tests; only the platform, desktop app and naming tests were run again on them, and they passed.
- Not run: macOS, Linux, a real call, a live microphone test.

Sources: [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing),
[Gemini Live free-tier guide (third party)](https://blog.laozhang.ai/en/posts/gemini-3-1-flash-live-free-api.md),
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx),
[pywebrtc-audio](https://pypi.org/project/pywebrtc-audio/),
[YuNet and SFace](https://mixpeek.com/models/yunet-sface),
[InsightFace licensing](https://www.insightface.ai/solutions/face-recognition-licensing).
