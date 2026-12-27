# People and voices

Settings > People and voices lets the assistant recognise people who **enrolled themselves**. Everybody
else is an unknown speaker. **Recognition is a convenience. It never approves anything**: no approval,
permission or power check reads its result.

## Enrolling

The person is here, reads the consent text, ticks it and reads at least 5 phrases (20 seconds of speech) into
the service's own microphone. Nothing is learned from background talk, old recordings, photos or messages, and
a profile never changes by itself. While a phrase is recorded it goes nowhere else: not to the wake word, not
online, not to disk. Unmute the microphone and finish any talk first.

The first enrolment downloads the voice model once (30 MB) and checks it.

## What is kept

- `data/<environment>/identity/identity.enc`: name, role, consent (who, when, which wording) and the templates
  (numbers, not sound), sealed with AES-256-GCM. It is not in the database and not in any backup.
- The key: `identity_key_<environment>` in this computer's credential store.
- "Last recognised" is in memory only.

If the key is missing or the file was changed, the page says the profiles are **locked**. Nothing is replaced;
the only way on is to restore the key, or delete everyone and enrol again.

**Delete** (or withdrawing the consent) removes the templates at once and changes the key, so older copies of
the file cannot be opened either. Only a note that a profile was deleted stays, without a name.

## Results

| Result | Meaning |
|---|---|
| recognised | At least `voice_threshold` alike, and clearly ahead of the next person; high or medium confidence |
| uncertain | Near the threshold, between two people, or voice and face disagree |
| unknown | Nobody who enrolled |
| not enough speech | Less than about 2 seconds |

A recording or a good imitation of a voice can fool it, and a photo can fool the face check. A noisy room, a cold
or another microphone can make it miss somebody.

## Settings

`[identity]` in `config.toml` (see `config.example.toml`). `guard_private = true` keeps private memory, business
data, approvals and computer actions out of a voice talk until the owner's voice is recognised. It only takes
access away. Turn it on after the owner has enrolled and pressed **Test** a few times: with it on and no owner
enrolled, nobody can use those by voice (the app still works). A check runs at most every 30 seconds, so a second
person who speaks right after the owner is noticed late.

The personal assistant also uses the result: once a check hears somebody else (or a voice it is not sure of),
she is Professional until the owner is heard again. With no owner enrolled, too little speech or a check that
could not run, she stays in her normal mode.

Saying "emergency stop" works for anybody, also with the guard on. The one exception is while an enrolment
phrase is being recorded (at most 15 seconds): that sound goes nowhere else, so use the button in the app.

Face recognition needs `face = true` and a camera; without them it says "not available".

## Models

| Model | For | Licence (read 2026-12-27) | Source |
|---|---|---|---|
| CAM++ English VoxCeleb, 3D-Speaker | voice | Apache-2.0 | [model card](https://modelscope.cn/models/iic/speech_campplus_sv_en_voxceleb_16k) |
| YuNet 2023mar | finding faces | MIT | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| SFace 2021dec | comparing faces | Apache-2.0 | [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |
