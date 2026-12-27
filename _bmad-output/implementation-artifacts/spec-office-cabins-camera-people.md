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
