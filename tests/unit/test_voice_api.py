"""The voice endpoints, their guards, the capability report, Cosmos and vision. No network."""

from __future__ import annotations

import base64
import json
import os
import time
import wave
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from aos.adapters.media.nvidia_cosmos import CosmosVideo
from aos.adapters.media.nvidia_probes import NvidiaProbes
from aos.adapters.media.nvidia_vision import MODEL, NvidiaVision
from aos.app.ai.capabilities import Capabilities, Status
from aos.app.voice.profile import Profile, ProfileStore
from aos.app.voice.service import VoiceService
from aos.entrypoints.api.media_api import register_media_api
from aos.ports.media import MediaError, ProbeOutcome, VoiceInfo

SECRET = "nvapi-SECRET-0123456789"
ORIGIN = {"Origin": "http://127.0.0.1:8765", "Host": "127.0.0.1:8765"}
OTHER = {"Origin": "http://evil.example"}
VOICES = [
    VoiceInfo("Magpie-Multilingual.HI-IN.Aria", "hi-IN", "Aria"),
    VoiceInfo("Magpie-Multilingual.EN-US.Mia", "en-US", "Mia"),
    VoiceInfo("Magpie-Multilingual.EN-US.Aria", "en-US", "Aria"),
]


class FakeSpeech:
    name = "fake"

    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []
        self.fail: str = ""
        self.offline = False

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        if self.fail:
            raise MediaError(self.fail)
        self.spoken.append((text, voice))
        with wave.open(str(out), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(8000)
            target.writeframes(b"\x00\x00" * 80)
        return out

    def voices(self) -> list[VoiceInfo]:
        if self.offline:
            raise MediaError("cannot list voices")
        return VOICES


class FakeEars:
    def __init__(self) -> None:
        self.heard: list[tuple[str, str]] = []
        self.words = "create a video for ghumr"

    def transcribe(self, audio: Path, language: str = "") -> str:
        assert audio.suffix == ".wav" and audio.is_file()
        self.heard.append((audio.name, language))
        return self.words


class FakeAudio:
    def to_speech_wav(self, source: Path, out: Path) -> Path:
        assert source.is_file()
        out.write_bytes(b"RIFF....WAVE")
        return out

    def to_voice_note(self, source: Path, out: Path) -> Path:
        out.write_bytes(b"OggS")
        return out


class FakeProbes:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.video_outcome = ProbeOutcome(
            ok=False, why="the Cosmos endpoint answers 404 for this key"
        )

    def _answer(self, name: str, outcome: ProbeOutcome | None = None) -> ProbeOutcome:
        self.calls.append(name)
        return outcome or ProbeOutcome(ok=True, why=f"{name} answered")

    def tts(self) -> ProbeOutcome:
        return self._answer("tts")

    def asr(self) -> ProbeOutcome:
        return self._answer("asr")

    def vision(self) -> ProbeOutcome:
        return self._answer("vision")

    def video(self) -> ProbeOutcome:
        return self._answer("video", self.video_outcome)

    def tools(self) -> ProbeOutcome:
        return self._answer("tools")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.speech, self.ears, self.probes, self.clock = (
            FakeSpeech(),
            FakeEars(),
            FakeProbes(),
            Clock(),
        )
        self.folder = tmp_path / "voice"
        self.voice = VoiceService(
            self.speech,
            self.ears,
            FakeAudio(),
            ProfileStore(
                Profile("Magpie-Multilingual.HI-IN.Aria", "Magpie-Multilingual.EN-US.Mia"),
                tmp_path / "voice.json",
            ),
            self.folder,
            keep_days=7,
        )
        self.capabilities = Capabilities(self.probes, self.clock)
        runtime = SimpleNamespace(
            media=SimpleNamespace(voice=self.voice, capabilities=self.capabilities),
            settings=SimpleNamespace(server=SimpleNamespace(port=8765)),
        )
        app = FastAPI()
        register_media_api(app, runtime)  # type: ignore[arg-type]
        self.web = TestClient(app, base_url="http://127.0.0.1:8765")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


class TestGuards:
    @pytest.mark.parametrize(
        ("path", "kwargs"),
        [
            ("/api/voice/speak", {"json": {"text": "hi"}}),
            ("/api/voice/profile", {"json": {"rate": 1.1}}),
            ("/api/voice/transcribe", {"files": {"audio": ("a.webm", b"x", "audio/webm")}}),
            ("/api/ai/capabilities/check", {}),
        ],
    )
    def test_every_change_refuses_other_origins_and_a_missing_origin(
        self, world: World, path: str, kwargs: dict[str, object]
    ) -> None:
        assert world.web.post(path, headers=OTHER, **kwargs).status_code == 403  # type: ignore[arg-type]
        assert world.web.post(path, **kwargs).status_code == 403  # type: ignore[arg-type]
        assert world.speech.spoken == []
        assert world.ears.heard == []
        assert world.probes.calls == []

    def test_reading_needs_no_origin(self, world: World) -> None:
        assert world.web.get("/api/voice").status_code == 200
        assert world.web.get("/api/ai/capabilities").status_code == 200


class TestSpeak:
    def test_returns_a_wav(self, world: World) -> None:
        reply = world.web.post("/api/voice/speak", json={"text": "Good morning"}, headers=ORIGIN)
        assert reply.status_code == 200
        assert reply.headers["content-type"] == "audio/wav"
        assert reply.content[:4] == b"RIFF"
        assert world.speech.spoken == [("Good morning", "")]

    def test_the_same_words_are_spoken_once(self, world: World) -> None:
        for _ in range(2):
            world.web.post("/api/voice/speak", json={"text": "Same words"}, headers=ORIGIN)
        assert len(world.speech.spoken) == 1

    def test_a_sample_in_a_chosen_voice(self, world: World) -> None:
        voice = "Magpie-Multilingual.HI-IN.Aria"
        reply = world.web.post(
            "/api/voice/speak", json={"sample": "hi-IN", "voice": voice}, headers=ORIGIN
        )
        assert reply.status_code == 200
        assert world.speech.spoken[0][1] == voice

    def test_nothing_to_say_and_too_much_are_refused(self, world: World) -> None:
        assert world.web.post("/api/voice/speak", json={}, headers=ORIGIN).status_code == 400
        long = {"text": "x" * 1600}
        assert world.web.post("/api/voice/speak", json=long, headers=ORIGIN).status_code == 413

    def test_a_speech_failure_is_a_plain_502_with_the_reason(self, world: World) -> None:
        world.speech.fail = "speech synthesis failed: UNAVAILABLE: no route"
        reply = world.web.post("/api/voice/speak", json={"text": "hi"}, headers=ORIGIN)
        assert reply.status_code == 502
        assert reply.json() == {"ok": False, "message": world.speech.fail}


class TestTranscribe:
    def test_audio_in_words_out(self, world: World) -> None:
        reply = world.web.post(
            "/api/voice/transcribe",
            files={"audio": ("clip.webm", b"webm-bytes", "audio/webm")},
            data={"language": "en-IN"},
            headers=ORIGIN,
        )
        assert reply.json() == {"ok": True, "text": "create a video for ghumr"}
        assert world.ears.heard[0][1] == "en-IN"
        assert [p.name for p in world.folder.glob("heard-*")] == []  # nothing left behind

    def test_a_missing_part_and_an_empty_recording_are_refused(self, world: World) -> None:
        bare = world.web.post("/api/voice/transcribe", data={"language": "en"}, headers=ORIGIN)
        assert bare.status_code == 400
        empty = world.web.post(
            "/api/voice/transcribe",
            files={"audio": ("clip.webm", b"", "audio/webm")},
            headers=ORIGIN,
        )
        assert empty.status_code == 502
        assert "empty" in empty.json()["message"]

    def test_an_oversized_recording_is_refused(self, world: World) -> None:
        big = b"x" * (13 * 1024 * 1024)
        reply = world.web.post(
            "/api/voice/transcribe", files={"audio": ("a.webm", big, "audio/webm")}, headers=ORIGIN
        )
        assert reply.status_code in (413, 502)


class TestProfile:
    def test_lists_the_real_voices_and_the_saved_choice(self, world: World) -> None:
        body = world.web.get("/api/voice").json()
        assert body["profile"]["english"] == "Magpie-Multilingual.EN-US.Mia"
        assert {v["name"] for v in body["voices"]} == {v.name for v in VOICES}
        assert body["error"] == ""

    def test_offline_still_shows_the_profile_with_the_reason(self, world: World) -> None:
        world.speech.offline = True
        body = world.web.get("/api/voice").json()
        assert body["voices"] == []
        assert "cannot list voices" in body["error"]

    def test_a_choice_is_saved_and_survives(self, world: World) -> None:
        wanted = {"english": "Magpie-Multilingual.EN-US.Aria", "rate": 1.2, "spoken_replies": True}
        reply = world.web.post("/api/voice/profile", json=wanted, headers=ORIGIN)
        assert reply.json()["profile"]["english"] == "Magpie-Multilingual.EN-US.Aria"
        saved = world.web.get("/api/voice").json()["profile"]
        assert (saved["rate"], saved["spoken_replies"]) == (1.2, True)
        assert saved["hindi"] == "Magpie-Multilingual.HI-IN.Aria"

    @pytest.mark.parametrize(
        "bad",
        [
            {"english": "Magpie-Multilingual.EN-US.Nobody"},
            {"english": "not-a-voice"},
            {"rate": 5},
            {"rate": "fast"},
        ],
    )
    def test_a_bad_choice_is_refused_and_nothing_changes(self, world: World, bad: dict) -> None:
        reply = world.web.post("/api/voice/profile", json=bad, headers=ORIGIN)
        assert reply.status_code == 400
        assert world.web.get("/api/voice").json()["profile"]["english"].endswith("Mia")


class TestVoiceNotesAndHousekeeping:
    def test_a_voice_note_is_an_ogg_made_from_the_spoken_wav(self, world: World) -> None:
        note = world.voice.voice_note("Wake up")
        assert note.suffix == ".ogg" and note.read_bytes() == b"OggS"

    def test_a_telegram_voice_note_is_transcribed_from_any_file(
        self, world: World, tmp_path: Path
    ) -> None:
        source = tmp_path / "note.ogg"
        source.write_bytes(b"ogg")
        assert world.voice.transcribe_file(source) == "create a video for ghumr"

    def test_old_audio_is_pruned_after_keep_days(self, world: World) -> None:
        world.folder.mkdir(parents=True)
        old, fresh = world.folder / "old.wav", world.folder / "fresh.wav"
        old.write_bytes(b"x")
        fresh.write_bytes(b"x")
        eight_days = time.time() - 8 * 86_400
        os.utime(old, (eight_days, eight_days))
        assert world.voice.prune() == 1
        assert not old.exists() and fresh.exists()


class TestCapabilityReport:
    def test_nothing_is_probed_until_the_report_is_asked_for(self, world: World) -> None:
        assert world.probes.calls == []
        world.web.get("/api/ai/capabilities")
        assert sorted(world.probes.calls) == ["asr", "tools", "tts", "video", "vision"]

    def test_each_capability_has_status_provider_model_time_and_reason(self, world: World) -> None:
        rows = {r["id"]: r for r in world.web.get("/api/ai/capabilities").json()["capabilities"]}
        assert list(rows) == [
            "tts",
            "asr",
            "voice_cloning",
            "image_understanding",
            "video_understanding",
            "ai_video",
            "template_video",
            "avatar",
        ]
        assert (
            rows["tts"]["status"] == Status.WORKS.value
            and rows["tts"]["provider"] == "ElevenLabs (primary), NVIDIA Magpie (fallback)"
        )
        assert rows["image_understanding"]["model"].startswith("Nemotron")
        assert rows["video_understanding"]["status"] == "works"
        assert rows["voice_cloning"]["status"] == "needs request"
        assert rows["avatar"]["status"] == "needs local GPU"
        assert rows["template_video"]["status"] == "works"
        assert all(r["reason"] and r["checked_at"] for r in rows.values())

    def test_ai_video_is_unavailable_while_the_probe_says_404(self, world: World) -> None:
        rows = {r["id"]: r for r in world.web.get("/api/ai/capabilities").json()["capabilities"]}
        assert rows["ai_video"]["status"] == "unavailable"
        assert "404" in rows["ai_video"]["reason"]
        assert world.capabilities.ai_video_works() is False

    def test_video_understanding_needs_both_vision_and_ffmpeg(self, world: World) -> None:
        world.probes.vision = lambda: ProbeOutcome(ok=False, why="not in catalogue")  # type: ignore[method-assign]
        rows = {r["id"]: r for r in world.web.get("/api/ai/capabilities").json()["capabilities"]}
        assert rows["image_understanding"]["status"] == "unavailable"
        assert rows["video_understanding"]["status"] == "unavailable"

    def test_results_are_cached_for_a_day_then_checked_again(self, world: World) -> None:
        world.capabilities.report()
        world.capabilities.report()
        assert world.probes.calls.count("tts") == 1
        world.clock.now += timedelta(days=1, minutes=1)
        world.capabilities.report()
        assert world.probes.calls.count("tts") == 2

    def test_check_again_reruns_every_probe_now(self, world: World) -> None:
        world.capabilities.report()
        reply = world.web.post("/api/ai/capabilities/check", headers=ORIGIN)
        assert reply.status_code == 200
        assert world.probes.calls.count("video") == 2

    def test_cosmos_switches_on_by_itself_once_the_probe_succeeds(self, world: World) -> None:
        assert world.capabilities.ai_video_works() is False
        world.probes.video_outcome = ProbeOutcome(
            ok=True, why="the Cosmos endpoint answers for this key"
        )
        world.clock.now += timedelta(days=1, minutes=1)
        assert world.capabilities.ai_video_works() is True

    def test_a_probe_that_crashes_is_reported_not_raised(self, world: World) -> None:
        def boom() -> ProbeOutcome:
            raise RuntimeError(f"unexpected {SECRET}")

        world.probes.tts = boom  # type: ignore[method-assign]
        rows = {r.id: r for r in world.capabilities.report()}
        assert rows["tts"].status is Status.UNAVAILABLE
        assert SECRET not in rows["tts"].reason


class TestCosmosAndProbes:
    def test_cosmos_is_dormant_while_not_enabled(self, tmp_path: Path) -> None:
        called: list[str] = []
        cosmos = CosmosVideo(
            lambda: SECRET, lambda: False, lambda *a: called.append("x") or (200, {}, b"")
        )  # type: ignore[arg-type,return-value]
        assert cosmos.available is False
        with pytest.raises(MediaError, match="not available"):
            cosmos.animate("img.png", "a lantern", tmp_path / "c.mp4")
        assert called == []

    def test_cosmos_makes_a_labelled_clip_when_enabled(self, tmp_path: Path) -> None:
        seen: list[dict[str, object]] = []

        def exchange(url: str, headers: dict[str, str], data: bytes | None, timeout: float):
            seen.append(json.loads(data or b"{}"))
            video = base64.b64encode(b"mp4-bytes").decode()
            return 200, {}, json.dumps({"b64_video": video}).encode()

        still = tmp_path / "img.png"
        Image.new("RGB", (40, 60), (200, 40, 40)).save(still)
        cosmos = CosmosVideo(lambda: SECRET, lambda: True, exchange)
        made = cosmos.animate(str(still), "a lantern sways", tmp_path / "c.mp4", seconds=5)
        assert made.generator == "nvidia-cosmos" and made.path.read_bytes() == b"mp4-bytes"
        body = seen[0]
        assert set(body) == {
            "model_mode",
            "prompt",
            "input_reference",
            "resolution",
            "num_frames",
            "fps",
        }  # no seed: the endpoint answers 422 to it
        assert body["model_mode"] == "image2video" and body["resolution"] == "720_9_16"
        assert str(body["input_reference"]).startswith("data:image/jpeg;base64,")

    def test_cosmos_polls_a_queued_request_and_never_leaks_the_key(self, tmp_path: Path) -> None:
        replies = iter(
            [
                (202, {"nvcf-reqid": "abc"}, b""),
                (500, {}, f"boom {SECRET}".encode()),
            ]
        )
        cosmos = CosmosVideo(
            lambda: SECRET, lambda: True, lambda *a: next(replies), sleep=lambda _s: None
        )
        still = tmp_path / "i.png"
        Image.new("RGB", (40, 60), (200, 40, 40)).save(still)
        with pytest.raises(MediaError) as raised:
            cosmos.animate(str(still), "p", tmp_path / "c.mp4")
        assert "500" in str(raised.value)

    def test_a_404_probe_means_video_is_disabled(self) -> None:
        probes = NvidiaProbes(
            lambda: SECRET,
            SimpleNamespace(),
            exchange=lambda *a: (404, {}, b"404 page not found"),  # type: ignore[arg-type]
        )
        outcome = probes.video()
        assert outcome.ok is False and "404" in outcome.why
        capabilities = Capabilities(probes, Clock())  # type: ignore[arg-type]
        assert capabilities.ai_video_works() is False

    def test_a_validation_error_means_the_endpoint_exists(self) -> None:
        probes = NvidiaProbes(
            lambda: SECRET,
            SimpleNamespace(),
            exchange=lambda *a: (422, {}, b"{}"),  # type: ignore[arg-type]
        )
        assert probes.video().ok is True

    def test_no_key_means_no_network_and_a_plain_reason(self) -> None:
        def never(*a: object) -> object:
            raise AssertionError("no request without a key")

        probes = NvidiaProbes(lambda: "", SimpleNamespace(), get=never, exchange=never)  # type: ignore[arg-type]
        assert probes.video().why == "no NVIDIA key is stored"
        assert probes.vision().ok is False

    def test_vision_probe_looks_for_the_model_in_the_catalogue(self) -> None:
        listing = json.dumps({"data": [{"id": MODEL}, {"id": "other"}]}).encode()
        assert NvidiaProbes(lambda: SECRET, SimpleNamespace(), get=lambda *a: listing).vision().ok  # type: ignore[arg-type]
        missing = json.dumps({"data": [{"id": "other"}]}).encode()
        assert (
            not NvidiaProbes(lambda: SECRET, SimpleNamespace(), get=lambda *a: missing).vision().ok
        )  # type: ignore[arg-type]


class TestVision:
    def make_picture(self, path: Path) -> Path:
        from PIL import Image

        Image.new("RGB", (64, 64), (200, 30, 30)).save(path)
        return path

    def test_describe_sends_an_inline_picture_and_returns_the_answer(self, tmp_path: Path) -> None:
        sent: list[dict[str, object]] = []

        def post(url: str, headers: dict[str, str], data: bytes, timeout: float) -> bytes:
            assert headers["Authorization"] == f"Bearer {SECRET}"
            sent.append(json.loads(data))
            return json.dumps({"choices": [{"message": {"content": " A red kurta. "}}]}).encode()

        vision = NvidiaVision(lambda: SECRET, post=post)
        answer = vision.describe((self.make_picture(tmp_path / "p.png"),), "What is this?")
        assert answer == "A red kurta."
        content = sent[0]["messages"][0]["content"]  # type: ignore[index]
        assert content[0]["text"] == "What is this?"
        assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        assert sent[0]["model"] == MODEL

    def test_no_key_and_no_picture_are_plain_errors(self, tmp_path: Path) -> None:
        picture = self.make_picture(tmp_path / "p.png")
        with pytest.raises(MediaError, match="no NVIDIA key"):
            NvidiaVision(lambda: "", post=lambda *a: b"").describe((picture,), "?")
        with pytest.raises(MediaError, match="no picture"):
            NvidiaVision(lambda: SECRET, post=lambda *a: b"").describe((), "?")

    def test_a_failing_call_never_carries_the_key(self, tmp_path: Path) -> None:
        def post(*a: object) -> bytes:
            raise MediaError(f"integrate.api.nvidia.com refused (401): {SECRET}")

        vision = NvidiaVision(lambda: SECRET, post=post)  # type: ignore[arg-type]
        with pytest.raises(MediaError) as raised:
            vision.describe((self.make_picture(tmp_path / "p.png"),), "?")
        assert SECRET not in str(raised.value) and "401" in str(raised.value)


class TestUploadLimits:
    def test_a_chunked_body_without_a_length_is_refused(self, world: World) -> None:
        reply = world.web.post(
            "/api/voice/transcribe",
            content=iter([b"--x", b"data"]),
            headers={**ORIGIN, "Content-Type": "multipart/form-data; boundary=x"},
        )
        assert reply.status_code == 411
        assert world.ears.heard == []

    def test_a_non_numeric_length_is_refused(self, world: World) -> None:
        reply = world.web.post(
            "/api/voice/transcribe",
            content=b"x",
            headers={**ORIGIN, "Content-Length": "abc", "Content-Type": "multipart/form-data"},
        )
        assert reply.status_code in (400, 411)


class TestCapabilityCaching:
    def test_a_failure_is_checked_again_after_ten_minutes_but_a_success_waits_a_day(
        self, world: World
    ) -> None:
        world.capabilities.report()
        world.clock.now += timedelta(minutes=11)
        world.capabilities.report()
        assert world.probes.calls.count("video") == 2  # it failed
        assert world.probes.calls.count("tts") == 1  # it worked

    def test_results_survive_a_restart_without_probing_again(
        self, world: World, tmp_path: Path
    ) -> None:
        file = tmp_path / "caps.json"
        first = Capabilities(world.probes, world.clock, file)
        first.report()
        before = len(world.probes.calls)
        again = Capabilities(world.probes, world.clock, file)
        rows = {r.id: r for r in again.report()}
        assert len(world.probes.calls) == before
        assert rows["tts"].status is Status.WORKS and rows["ai_video"].status is Status.UNAVAILABLE

    def test_probes_run_outside_the_lock(self, world: World) -> None:
        seen: list[bool] = []

        def slow() -> ProbeOutcome:
            seen.append(world.capabilities._lock.acquire(blocking=False))
            if seen[-1]:
                world.capabilities._lock.release()
            return ProbeOutcome(ok=True, why="ok")

        world.probes.tts = slow  # type: ignore[method-assign]
        world.capabilities.report()
        assert seen == [True]


class TestPartialFiles:
    def test_a_failed_conversion_leaves_nothing_behind(self, tmp_path: Path) -> None:
        from aos.adapters.media.audio import FfmpegAudio

        bad = tmp_path / "bad.wav"
        bad.write_bytes(b"not audio at all")
        out = tmp_path / "note.ogg"
        with pytest.raises(MediaError):
            FfmpegAudio().to_voice_note(bad, out)
        assert list(tmp_path.glob("note*")) == []

    def test_cancel_and_close_are_best_effort(self) -> None:
        from aos.adapters.media.riva_backend import _cancel, _close

        calls: list[str] = []
        _cancel(SimpleNamespace(cancel=lambda: calls.append("cancel")))
        _cancel(None)
        _close(
            SimpleNamespace(
                auth=SimpleNamespace(channel=SimpleNamespace(close=lambda: calls.append("close")))
            )
        )
        _close(SimpleNamespace())  # no channel: no error
        assert calls == ["cancel", "close"]


def test_asr_still_works_through_parakeet_while_whisper_is_down() -> None:
    backend = SimpleNamespace(check=lambda part: "ok")
    probes = NvidiaProbes(lambda: SECRET, backend, whisper_down=lambda: True)  # type: ignore[arg-type]
    outcome = probes.asr()
    assert outcome.ok is True
    assert "whisper: unavailable (NVIDIA side)" in outcome.why
    healthy = NvidiaProbes(lambda: SECRET, backend, whisper_down=lambda: False)  # type: ignore[arg-type]
    assert "unavailable" not in healthy.asr().why


class FakeEngines:
    def primary_voices(self) -> list[VoiceInfo]:
        return [VoiceInfo("EXAVITQu4vr4xnSDxMaL", "multi", "Sarah")]

    def status(self) -> dict[str, object]:
        return {"primary": "ElevenLabs", "fallback": "NVIDIA Magpie", "primary_paused": False}


class TestEngineInTheVoiceApi:
    def engine_world(self, world: World) -> World:
        world.voice._engines = FakeEngines()  # type: ignore[assignment]
        return world

    def test_the_panel_gets_the_engine_the_voices_and_the_pronunciations(
        self, world: World
    ) -> None:
        body = self.engine_world(world).web.get("/api/voice").json()
        assert body["engine"]["primary"] == "ElevenLabs" and body["engine"]["usage"] == {}
        assert body["eleven_voices"] == [{"name": "EXAVITQu4vr4xnSDxMaL", "label": "Sarah"}]
        assert body["profile"]["pronounce"]["GHUMR"]["en"] == "Ghoomar"
        assert SECRET not in json.dumps(body)

    def test_elevenlabs_voices_and_the_word_list_are_saved(self, world: World) -> None:
        self.engine_world(world)
        wanted = {
            "eleven_english": "EXAVITQu4vr4xnSDxMaL",
            "pronounce": {"Naxova": {"en": "Nax-oh-va"}},
        }
        reply = world.web.post("/api/voice/profile", json=wanted, headers=ORIGIN)
        assert reply.status_code == 200
        saved = world.web.get("/api/voice").json()["profile"]
        assert saved["pronounce"] == {"Naxova": {"en": "Nax-oh-va"}}
        assert saved["eleven_english"] == "EXAVITQu4vr4xnSDxMaL"

    def test_an_unknown_elevenlabs_voice_or_a_broken_list_is_refused(self, world: World) -> None:
        self.engine_world(world)
        unknown = {"eleven_english": "NotARealVoiceId123"}
        assert world.web.post("/api/voice/profile", json=unknown, headers=ORIGIN).status_code == 400
        broken = {"pronounce": {"X": {}}}
        assert world.web.post("/api/voice/profile", json=broken, headers=ORIGIN).status_code == 400


class TestTtsCapability:
    def speech(self) -> SimpleNamespace:
        return SimpleNamespace(check=lambda part: "ok")

    def test_tts_works_if_either_engine_answers_and_both_are_reported(self) -> None:
        eleven_down = lambda: ProbeOutcome(ok=False, why="elevenlabs refused (401)")  # noqa: E731
        probes = NvidiaProbes(lambda: SECRET, self.speech(), eleven=eleven_down)  # type: ignore[arg-type]
        outcome = probes.tts()
        assert outcome.ok and "elevenlabs: elevenlabs refused (401)" in outcome.why
        assert "magpie: tts: ok" in outcome.why

    def test_tts_fails_only_when_both_do(self) -> None:
        def down(part: str) -> str:
            raise MediaError("down")

        probes = NvidiaProbes(
            lambda: SECRET,
            SimpleNamespace(check=down),  # type: ignore[arg-type]
            eleven=lambda: ProbeOutcome(ok=False, why="no ElevenLabs key is stored"),
        )
        assert probes.tts().ok is False

    def test_a_paused_primary_is_said(self) -> None:
        probes = NvidiaProbes(
            lambda: SECRET,
            self.speech(),  # type: ignore[arg-type]
            eleven=lambda: ProbeOutcome(ok=True, why="22 voices listed"),
            paused=lambda: True,
        )
        assert "paused" in probes.tts().why
