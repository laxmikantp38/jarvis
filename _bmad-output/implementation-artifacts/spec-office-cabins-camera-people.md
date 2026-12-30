---
title: 'Office: own cabins, camera screen, living people, no sidebar'
type: 'feature'
created: '2026-12-27'
status: 'built'
baseline_commit: '5805977'
---

## Asked (owner, 2026-12-27)
No left sidebar; a click on any team member opens their details in a modal; the owner's cabin and the personal assistant's
are separate; the growth officer's cabin and the assistant's take the Meeting Room's place; the camera is small at the top
centre and a click shows it centred at 60 % of the screen; everybody behaves like a relaxed human.

## Built
- `scripts/office_scene.py` makes the picture from the owner's painted scene (`office-scene-v2.webp`, unchanged): the rooms
  without people (v3 and its depth layers) and each person cut out (`people/`), with their places in `figures.json`.
- `Figure.tsx` + `life.css`: breathing, shifting, looking about, blinking; typing at work, nodding while speaking.
- `Camera.tsx`: the newest picture through `GET /api/identity/camera/picture` (this computer only, never stored), about one a
  second when small and six when large.
- `Modal.tsx`, `MemberModal.tsx`: used by the office, the AI Team page and the Command Center.
- The menu (all pages) opens from the button at the top left. Meetings gather round the lounge table.
- `lib/pace.ts`: one clock, about 16 pictures a second, for every endless animation.

## Measured (this PC, 4 cores, 1600 x 960, share of the whole PC)
In use: 48 % before the shared clock, 11 % after. Left alone: 5 %, with the people still moving.

## Replaced the same night: an office for each computer
The owner's two designs replaced the painted scene. Windows is one shared cyan office, the Mac a wall of orange glass cabins;
the company's name, tagline and logo come from `company.toml`. `scripts/office_designs.py` cuts the people out and writes
`public/assets/studio/offices/{windows,mac}/` and `pages/office/seats.json`; `office_scene.py` and the v3 pictures are gone.
The real team keeps its names and jobs (the assistant in Aria's seat, the CTO and the growth officer for Kiara and Zara).
The office draws its own header; `?office=mac` previews the other one. The small camera shows its number (`CAM-01`).

## The voice broke up on the Mac
`audio.py`: the output stream keeps at least 0.2 s ready (a Mac's default is about 0.01 s), and speech starts with a 0.2 s
reserve, gathered again if it runs dry. After a talk the log says how often it ran dry. Not yet heard on the Mac.

## Later the same night: women's team, one header, the meeting, lighter on the computer
- **Team:** the CTO is Kiara Malhotra (key `engineer`) and the growth officer Zara (key `growth`), with women's voices; this replaces
  "keeps its names" above. Jobs, memory and approvals did not change. The old names still reach them (`domain/team/formerly.py`).
- **One header:** `app/AppHeader.tsx` puts the office's own header on every page; below it a slim bar has the page's title and status.
- **Meeting:** `MeetingRoom.tsx` fills the screen with everybody at two tables; they glide in from their cabins. "Back to cabins"
  leaves the meeting running, "End meeting" ends it.
- **Camera:** still small at the top centre; a click opens it at 80 % of the screen (was 60 %).
- **Restart:** the header's round arrow, the System chip and the owner menu; `POST /api/system/restart`, `desktop/again.py`.
- **Load:** one heavy job at a time on at most half the cores (`common/workhold.py`); memory limits and a restart of stuck work with a
  Telegram note (`app/system/limits.py`). Ten minutes with the window open: 3 to 15.5 % of the PC, memory steady.
- **Reels:** `motion_edit.py` used `render` without importing it from 21:03 until this fix, so every reel failed; a test now covers it.
- **Company name:** `COMPANY_NAME` in the environment or `.env` wins over `company.toml`.

## 2026-12-28: the new rooms with the first office's life (owner: "combine both, remove unnecessary")
- **Back, in both offices:** the assistant's globe with its name and voice colours (`fx/Hologram.tsx`; the eighth place in the Mac's
  wall), the room leaning with the mouse (`office/tilt.ts`), neon and city lights, swaying plants, steam, the screen's light and typing
  hands while somebody works (`fx/RoomLife.tsx`, `fx/Figure.tsx`), a line of light for every real hand-off (`fx/Beams.tsx`).
  All places are in `office/life.ts`. While nobody touches the mouse only the people go on, slower.
- **Gone:** the microphone and camera icon on every card (one word says the state), version labels, the page label in the header,
  the wall slogan, the cabin numbers, the painted buttons behind the real ones.
- The Mac's lower row is in line with the upper one (`in_line` in `scripts/office_designs.py`).

## 2026-12-29: one fixed frame

The drawer is gone. `app/AppHeader.tsx` (company, assistant, every page as an icon) and `app/AppFooter.tsx` (states, controls, machine, owner) are drawn once by `Shell` for every page, the office included; `app/frame.ts` sizes them. The office fills the room between them. The message bar opens from the chat button in the footer.
