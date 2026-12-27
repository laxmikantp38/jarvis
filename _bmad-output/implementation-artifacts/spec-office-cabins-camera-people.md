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
