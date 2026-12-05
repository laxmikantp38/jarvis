---
title: 'Virtual Office: resting / thinking+typing animations, and real meetings in the meeting room'
type: 'feature'
created: '2026-11-29'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\ghumr\_bmad-output\implementation-artifacts\spec-jarvis-animate-existing-design.md'
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\designs\08_Virtual_Office_Final.png'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The owner (2026-11-29) wants the team animated by their state:
- When idle, they should look as if they are resting.
- When working, they should look as if they are thinking and typing.
- When a meeting is asked for, "all should be in the meeting room".

The office is a flat painted scene with sprite layers cut from it (see the animate-existing-design spec). The design and art stay unchanged, and every animation is driven by real state. The assistant's display name is configuration only.

**Approach:**
- **Richer pose cycles** on the existing sprite layers.
- **A real meeting feature in the backend:** an owner-started meeting that gathers each employee's actual status into minutes.
- **The meeting in the office:** while a meeting is active, the employees' figures leave their cabins and appear seated around the meeting-room table, with a short glowing transit between the rooms.

## Boundaries & Constraints

**Always:**

**Resting (idle; no running job):** a calm loop per person, each slightly out of phase.
- The body leans back a little in the chair (a small rotate/translate of the upper-body sprite), with slow breathing.
- Head tilt and an occasional slow look around (every 8–15 s).
- Hands still, and the monitors dim to a screensaver glow.
- An optional tiny steam wisp from a cup, only if a cup is painted on that desk. No new objects are added.

**Working (in_progress or planning):** alternate between two modes, using the real job:
- Typing bursts of 4–8 s: hands move, code or content scrolls on the screens.
- Thinking pauses of 2–4 s: hands stop, the head tilts slightly up, and a small glowing "thinking" indicator (three dots or an idea spark) appears above the head.
- Planning leans toward more thinking; in_progress leans toward more typing.
- Role screens as already built: code, test ticks, planner, timeline.
- The status bar shows the real task and progress.

**Other states:** waiting, completed and failed keep their current glows.

**A real meeting:**
- **Endpoints:**
  - `POST /api/meeting` with `{topic?, members?}`. Members default to all four employees. Guarded.
  - `POST /api/meeting/end`, guarded.
  - `GET /api/meeting` returns the current meeting or none.
- **State:** a small persisted file under `data/<env>/state/`. No schema change.
- **While active:**
  - The chief collects each attendee's real status: current job, progress, the last finished job, any blocker or waiting approval.
  - The chief writes meeting minutes to the conversation, through the existing persistent conversation, as an assistant message.
  - The minutes are sent to the owner (in-app, and Telegram if it is enabled), respecting the business/personal separation rules: a personal (etu) item appears only in the owner's own copy.
  - Employees' running jobs continue. The meeting is presentational plus minutes and does not pause work.
- **Start and end:** the meeting ends by `POST end`, the Office's "End meeting" button, or automatically after 10 minutes, or after 2 minutes once the minutes are posted. Start it with any of:
  - the Office "Meeting Room" button, which becomes "Call meeting" / "End meeting";
  - a command-bar or Telegram phrase like "call a meeting" or "team meeting", via intake;
  - Telegram `/meeting`.
- **Events:** emit `meeting.started` and `meeting.ended` on the existing event bus. Update the stream test's event-type count accordingly.

**Meeting in the office:**
- **Leaving the cabins:** on `meeting.started`, each attendee's figure fades out of its cabin over about 0.6 s. A glowing light trail travels to the meeting room over about 1.2 s.
- **Seated:** figures fade in seated around the meeting-room table. Use the four people as small seated sprites, cut from the same art at the scale the meeting-room chairs need, and placed on the painted chairs.
- **While seated:**
  - The meeting-room screen shows the topic.
  - Each seated figure gets subtle talking or nodding motion.
  - Speaking turns highlight in order while the minutes are being gathered.
- **Ending:** on `meeting.ended` the figures return, reversing the transit.
- **Empty cabins:** while the people are away, each cabin shows an empty desk, with the sprite hidden and the painted person covered by an empty-chair patch cut from the clean background asset.
- **The rail:** the Live Operations rail shows each attendee as "In meeting".
- **Reduced motion or animations off:** the figures stay at their desks, and only a "Meeting in progress" chip on the meeting-room plate shows the meeting.

**Honesty:** a figure looks busy only when its real job is running. The meeting shows only when a real meeting is active.

**Tests:**
- pytest: the meeting API and its guards, minutes built from real job data (fakes), the auto-end, intake phrases and `/meeting`, the separation of personal items, and the events.
- Vitest: the pose selection (resting / typing / thinking alternation driven by state), the meeting layout switch, and reduced motion.

**Proof:**
- frames for resting, working and a meeting (started live with `POST /api/meeting`, then ended);
- fps on both pages;
- an animations-off diff, which must be unchanged.

- Decision (owner, 2026-11-29): continuous run pre-approved.

**Never:**
- No new art style and no redesign.
- No fake activity.
- No pausing of real work for a meeting.
- No hard-coded product name.
- No git commits.

</frozen-after-approval>

- 2026-12-05: closed on the owner's "flush all pending". Code audit: built and tested (pytest 1192, tsc, vitest 223 green). Remaining live/visual checks moved to deferred-work.md.
