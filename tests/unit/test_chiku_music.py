"""Music choice: subfolder match first, then a keyword in the file name, else random; seeded."""

from __future__ import annotations

from pathlib import Path

import pytest

from aos.app.marketing.chiku.jobspec import BlockedError, Music
from aos.app.marketing.chiku.tracks import groups, pick_random, resolve_exact, scan


def music(**over: object) -> Music:
    base = {"mode": "local_mp3_random", "track": "", "title": "", "artist": "",
            "start_seconds": 0.0, "volume": 1.0}
    return Music(**{**base, **over})  # type: ignore[arg-type]


def library(root: Path, *names: str) -> Path:
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
    return root


def test_the_scan_is_recursive_and_takes_mp4_files_with_audio(tmp_path: Path) -> None:
    library(tmp_path, "a.mp3", "festive/b.mp4", "deep/er/c.m4a", "notes.txt", "cover.png")
    found = [p.relative_to(tmp_path).as_posix() for p in scan(tmp_path)]
    assert found == ["a.mp3", "deep/er/c.m4a", "festive/b.mp4"]


def test_a_matching_subfolder_beats_a_keyword_in_a_file_name(tmp_path: Path) -> None:
    library(tmp_path, "festive/plain.mp3", "pop/romantic-night.mp3", "pop/other.mp3")
    for seed in range(20):
        pick = pick_random(tmp_path, f"job-{seed}", music(type="festive", keywords=("romantic",)))
        assert pick.relative == "festive/plain.mp3"
        assert pick.reason == "matched subfolder 'festive'"


def test_the_mood_words_and_keywords_match_subfolders_too(tmp_path: Path) -> None:
    library(tmp_path, "romantic/a.mp3", "sad/b.mp3")
    pick = pick_random(tmp_path, "j1", music(mood="romantic Bollywood"))
    assert pick.relative == "romantic/a.mp3"
    pick = pick_random(tmp_path, "j1", music(keywords=("sad",)))
    assert pick.relative == "sad/b.mp3"


def test_a_keyword_in_the_file_name_is_next(tmp_path: Path) -> None:
    library(tmp_path, "one.mp3", "two.mp3", "rahul-romantic-song-536831.mp3")
    pick = pick_random(tmp_path, "j", music(keywords=("romantic",)))
    assert pick.relative == "rahul-romantic-song-536831.mp3"
    assert pick.reason == "keyword 'romantic' in filename"
    assert pick.candidates == 3 and pick.matched == 1


def test_no_match_is_random_from_the_whole_folder(tmp_path: Path) -> None:
    library(tmp_path, *(f"song-{i}.mp3" for i in range(12)))
    picks = {pick_random(tmp_path, f"job-{i}", music(type="zzz")).relative for i in range(40)}
    assert len(picks) > 3  # not always the same one
    one = pick_random(tmp_path, "job-1", music(type="zzz"))
    assert one.reason == "random" and one.matched == 0 and one.candidates == 12


def test_the_pick_is_seeded_by_the_job_id(tmp_path: Path) -> None:
    library(tmp_path, *(f"song-{i}.mp3" for i in range(12)))
    first = pick_random(tmp_path, "ghumr-romansilk", music())
    assert all(pick_random(tmp_path, "ghumr-romansilk", music()).relative == first.relative
               for _ in range(5))


def test_exclusions_move_a_reshuffle_on_and_run_out_honestly(tmp_path: Path) -> None:
    library(tmp_path, "a.mp3", "b.mp3", "c.mp3")
    tried: set[str] = set()
    for version in range(3):
        pick = pick_random(tmp_path, "j", music(), frozenset(tried), salt=f"#v{version}")
        assert pick.relative not in tried
        tried.add(pick.relative)
    with pytest.raises(BlockedError, match="no other one"):
        pick_random(tmp_path, "j", music(), frozenset(tried), salt="#v9")


def test_an_empty_or_missing_library_blocks(tmp_path: Path) -> None:
    with pytest.raises(BlockedError, match="no audio files"):
        pick_random(tmp_path, "j", music())
    with pytest.raises(BlockedError, match="music_folder"):
        pick_random(tmp_path / "nope", "j", music())
    with pytest.raises(BlockedError, match="music_folder"):
        pick_random(None, "j", music())


def test_exact_names_never_fall_back_to_another_track(tmp_path: Path) -> None:
    library(tmp_path, "Sajna Se Milne Jaana.mp3", "festive/Other.mp3")
    assert resolve_exact(tmp_path, "Sajna Se Milne Jaana").name == "Sajna Se Milne Jaana.mp3"
    assert resolve_exact(tmp_path, "other").name == "Other.mp3"
    with pytest.raises(BlockedError, match="no substitute"):
        resolve_exact(tmp_path, "Missing")


def test_groups_for_the_music_section(tmp_path: Path) -> None:
    library(tmp_path, "z.mp3", "festive/a.mp3", "festive/b.mp3", "pop/c.mp3")
    assert groups(tmp_path) == [
        ("(top level)", ["z.mp3"]), ("festive", ["festive/a.mp3", "festive/b.mp3"]),
        ("pop", ["pop/c.mp3"])]


def test_the_real_library_has_audio_and_a_romantic_track() -> None:
    root = Path(__file__).resolve().parents[2] / "assets" / "music"
    if not root.is_dir():
        pytest.skip("no local music library on this machine")
    assert len(scan(root)) > 10
    pick = pick_random(root, "ghumr-romansilk-test-2026-12-23",
                       music(type="festive", mood="romantic Bollywood",
                             keywords=("romantic", "festive", "bollywood", "sajna")))
    assert "romantic" in pick.relative.lower() or "bollywood" in pick.relative.lower()
