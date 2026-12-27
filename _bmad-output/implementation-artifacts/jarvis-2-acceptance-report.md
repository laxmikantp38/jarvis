# JARVIS 2.0 acceptance report, 27 December 2026, 06:30

Built and tested overnight on the owner's Windows PC. Nothing is committed. The live copy was not started here, because another
copy (most likely the Mac) was using Telegram at 03:20 and again at 06:30. The live database is unchanged.

**What the results mean**
- **Worked:** done for real on this PC, in a separate test copy (own data, no Telegram, voice off) or directly on its devices.
- **Tests only:** passes automated tests, generated audio or text samples. Not yet proven in real use.
- **Waiting:** needs the owner, another person, a camera, or another computer.

**Totals: 13 worked, 27 tests only, 9 waiting.** No check is known to fail. Weak spots are written beside each one.

## Always-on voice
| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | Assistant wakes on first attempt | Tests only | Computer-made voices: 24/24 clean, 23/24 with noise; 9/10 played live through the PC's internal audio loop |
| 2 | Mona wakes | Tests only | 24/24 clean, 21/24 with noise; 8/10 through the audio loop |
| 3 | Service works without the dashboard | Tests only | The service took commands with no window open; the voice was off |
| 4 | Follow-ups without the name | Tests only | Follow-up commands worked in chat; by voice only with fakes |
| 5 | Yes/no in context | Tests only | Not tried with the live voice model |
| 6 | Conversation timeout | Tests only | 15 s, extended while speaking |
| 7 | Interrupt speech | Tests only | Usually 0.3-0.5 s, up to 0.8 s (target was 0.3). "Ruko" caught 3 of 5 |
| 8 | Does not trigger itself | Tests only | 0 self-interruptions on generated audio; the room test proved nothing because the microphone was silent |
| 9 | Microphone loss recovered | Tests only | Not unplugged for real |
| 10 | Resumes after restart | Worked | Test copy back in about 8 s, a waiting approval kept |

## Desktop automation
| # | Check | Result | Evidence |
|---|---|---|---|
| 11 | Open the browser | Worked | 3.7 s. Its own Chrome window, as the owner chose, not the everyday one |
| 12 | Open YouTube | Worked | Same run |
| 13 | Search Bollywood 2011 | Worked | |
| 14 | Start a suitable video | Worked | 8.3 s in the first run ("Rabba Mein Toh", Mausam, 2011) |
| 15 | Verify playback | Worked | Reads the player. Says "an advertisement is playing first" instead of claiming success |
| 16 | Pause and resume | Worked | About 1.2 s each. During an advertisement, resume is "not confirmed" |
| 17 | Change by follow-up | Worked | "play romantic songs": 8.3 s. Next: 5.7 s |
| 18 | Cancel a task | Worked | Emergency stop: 1.1 s with music, also while the browser was still starting |
| 19 | Close the browser | Worked | 0.8 s |

## Mona
| # | Check | Result | Evidence |
|---|---|---|---|
| 20 | Her voice | Waiting | The owner has to hear it |
| 21 | English and Hinglish | Tests only | Text samples in `evidence/phase5/companion-replies.md` |
| 22 | Personality | Tests only | Warm and playful. **Weak spot:** without tools, 3 of 12 replies invented schedule details |
| 23 | Professional mode | Tests only | |
| 24 | No repeated greetings | Tests only | Greetings are off by default |

## Identity
| # | Check | Result | Evidence |
|---|---|---|---|
| 25 | Owner's voice | Waiting | Enrolment |
| 26 | Family voices | Waiting | Each person's own consent and enrolment |
| 27 | Unknown stays unknown | Tests only | Same voice at least 0.755, others at most 0.431, needed 0.60 (3 computer voices) |
| 28 | Several speakers | Tests only | |
| 29 | Speaker or person mentioned | Tests only | |
| 30 | Enrolled faces | Waiting | No camera |
| 31 | Unknown faces | Waiting | No camera |
| 32 | Voice and face disagree | Tests only | Says "uncertain" |
| 33 | Delete completely | Tests only | Also changes the key, so old copies cannot be opened |

## Security
| # | Check | Result | Evidence |
|---|---|---|---|
| 34 | Others cannot reach private data | Tests only | `guard_private` is off until the owner has enrolled. A second speaker is noticed within up to 30 s |
| 35 | Risky commands need approval | Worked | Opening PowerShell asked for approval; a shell command was refused |
| 36 | Camera and microphone separate | Waiting | No camera |
| 37 | Biometric data protected | Tests only | AES-256-GCM, key in the system's credential store |
| 38 | Outside content cannot give orders | Tests only | Forwarded messages, other websites and the app's own address are refused. Not proven: whether a model could be talked into something |

## Systems and computers
| # | Check | Result | Evidence |
|---|---|---|---|
| 39 | Windows | Worked | Except the voice in the room (microphone) and face recognition |
| 40 | macOS | Waiting | |
| 41 | Linux | Waiting | |
| 42 | Missing features handled | Tests only | |
| 43 | Send work to another computer | Tests only | Two programs on this PC, with a stand-in desktop |
| 44 | Telegram remote control | Waiting | Real Telegram was not used |

## Performance
| # | Check | Result | Evidence |
|---|---|---|---|
| 45 | Background CPU and memory | Worked | Service at rest: 0.0% CPU, 174-206 MB. Measured separately: wake word about 3.4% of one core and 63 MB; browser about 550 MB while playing |
| 46 | Wake word delay | Tests only | Median 0.45 s after the last sound, 0.51 s with noise; longest 0.77 s |
| 47 | False and missed wakes | Tests only | 0 false in 36 sentences; misses as in 1 and 2 |
| 48 | Recovery after failures | Tests only | Service restart about 8 s; microphone recovery only simulated |
| 49 | Closing the dashboard keeps the audio | Tests only | The service runs without a window; not tried with the voice on |

## Automated tests on the final code
- Backend: 3,265 passed, 12 skipped, 0 failed. Real browser: 5 passed. Interface: 366 passed, types clean.
- `test_telegram_webhook.py` is left out: it tests an example file and fails inside the installed Telegram library, also on the old code.
- After that run one browser fix was made (below); the 111 browser, naming and size tests passed again, not the whole suite.

## Found and fixed during the night
- **Music sometimes never started.** The address filter kept every connection open until Chrome ran out. Reproduced, fixed, then 8 videos in a row.
- **Security review.** Public comments without approval through a file from the reel partner; first comments not shown on the approval card; any program could
  be opened without approval; forwarded messages could approve; and eight smaller points. Fixed, with tests.
- **Retired AI models.** Two first-choice models no longer exist. They are now skipped; the saved lists still need the owner's OK.

## Known limits
- A recording can fool the voice check, a photo the face check. Recognition never approves anything.
- Many short web requests could still leak data slowly; delegated jobs do not inherit "has read outside content".
- Terminals inside other apps, such as VS Code, are not recognised as terminals.
- Forwarded Telegram messages are now ignored completely, also as plain text for the team.
- Reminder voice notes and call lines still say "sir" in every mode.
- Over a slow Tailscale link a second computer may often stay silent when it hears its name.
- The Chiku job file cannot be corrected under the same job id; a corrected job needs a new id.
