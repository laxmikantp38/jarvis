---
title: 'Separate talking module with auto-pause'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: '5805977'
---

## Intent
Both computers are modest. Talking to the owner must stay smooth whatever the team is doing, and team work must give way
at once, lose nothing, and carry on by itself afterwards.

## Processes
- **Talking process** (`aos.talking`): microphone, wake word, live talk, speaker, camera, speaker check. Raised priority. A child
  of the service, spoken to over its own pipe (no port); it ends when the service ends and is started again if it crashes.
- **Service**: Telegram, app, database, and the members' own steps, which are almost all waiting for a model or a website.
- **Work processes**, one per heavy step: drawing a reel's frames, every ffmpeg run. Lowest priority. These hold the CPU load.
- Not one Python per member: six more would cost about 1 GB of memory on the computers this is meant to relieve.

## Behaviour
- Talking starts with: a wake word or an open voice talk, a live call, typing in the app's chat, a chat message to the team.
  Buttons, approvals and fixed commands are not a discussion.
- Then, at once: work processes are suspended (SIGSTOP/SIGCONT, NtSuspend/NtResume through psutil); no queued job, automation,
  scheduled post or morning run starts; a member's step in progress is finished, then the job waits in place before the next.
- A step is one tool call or one model answer; for publishing, one platform. A step in progress is never cut or killed.
- Work asked for in this very talk runs (its answer is the talk); its heavy processes still wait.
- Over: 60 s quiet (`[talking] resume_after_s`), or he says bye/stop. Work goes on from the same line, not from the brief.
- "pause team" holds until "resume team". "resume team" during a talk keeps the team running until that talk is over.
- Alarms, reminders, escalation, backup and the heartbeat are never held: they get their own loop, apart from team work.
- Every pause and resume is logged with time and reason. After 5 s, whatever has not paused is named (log, app, Telegram);
  nothing is killed.
- Telegram hears about a pause only when it held something, so ordinary chat does not add two messages each time.

## Tests
(a) a real CPU-burning process and a running job: both held within 2 s, CPU falls, the talking gate stays open;
(b) after the quiet time both go on and finish with every step done once; (c) a two-platform publish with fake accounts: the
first platform completes, the second waits, each is published exactly once. No real post is made.
