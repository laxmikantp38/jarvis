"""The bridge kit's job routes: a job is written once, and nobody can post the service's state.

Runs the kit's own file against a temp folder on a free loopback port, never the real inbox.
"""

from __future__ import annotations

import http.client
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tests.unit.chiku_support import job
from tests.unit.test_chiku_briefs import TOKEN, bridge  # noqa: F401 - the fixture


def ask(base: str, method: str, path: str, body: bytes = b"") -> tuple[int, dict[str, Any]]:
    line = http.client.HTTPConnection(urlsplit(base).netloc, timeout=5)
    line.request(method, path, body, {"Authorization": f"Bearer {TOKEN}"})
    answer = line.getresponse()
    return answer.status, json.loads(answer.read())


def post(base: str, data: object) -> tuple[int, dict[str, Any]]:
    return ask(base, "POST", "/jobs", json.dumps(data).encode())


def test_state_status_and_unknown_keys_are_dropped(bridge: Any) -> None:  # noqa: F811
    module, base = bridge
    code, body = post(base, job(status="published", studio={"approval_id": "x"}, extra=1))
    assert code == 201 and body["status"] == "awaiting_video"
    assert body["ignored_keys"] == ["extra", "studio"]
    stored = json.loads((module.INBOX / "ghumr-test-1" / "job.json").read_text("utf-8"))
    assert stored == job(status="awaiting_video")


def test_a_job_is_never_overwritten_but_the_same_request_is_fine(bridge: Any) -> None:  # noqa: F811
    module, base = bridge
    assert post(base, job())[0] == 201
    assert post(base, job())[0] == 200  # a retry whose answer was lost
    held = (module.INBOX / "ghumr-test-1" / "job.json").read_bytes()
    code, body = post(base, job(first_comment="other words"))
    assert code == 409 and "new job_id" in body["error"]
    assert post(base, job(job_id="GHUMR-test-1"))[0] in {409, 201}  # one folder on Windows
    assert (module.INBOX / "ghumr-test-1" / "job.json").read_bytes() == held
    assert ask(base, "PUT", "/jobs/ghumr-test-1/video", b"reel")[0] == 200
    assert post(base, job())[0] == 409  # taken: not even the same words start it again


def test_the_video_is_taken_once(bridge: Any) -> None:  # noqa: F811
    module, base = bridge
    post(base, job())
    assert ask(base, "PUT", "/jobs/ghumr-test-1/video", b"first")[0] == 200
    code, body = ask(base, "PUT", "/jobs/ghumr-test-1/video", b"second")
    assert code == 409 and body["status"] == "ready"
    folder: Path = module.INBOX / "ghumr-test-1"
    assert (folder / "reel-muted.mp4").read_bytes() == b"first"
    assert sorted(p.name for p in folder.iterdir()) == ["job.json", "reel-muted.mp4"]


def test_old_state_in_a_job_file_is_not_served(bridge: Any) -> None:  # noqa: F811
    module, base = bridge
    folder = module.INBOX / "ghumr-test-1"
    folder.mkdir(parents=True)
    old = job(status="published", studio={"approval_id": "secret-ish"})
    (folder / "job.json").write_text(json.dumps(old), encoding="utf-8")
    code, body = ask(base, "GET", "/jobs/ghumr-test-1")
    assert code == 200 and body["job"]["status"] == "published" and "studio" not in body["job"]
    assert ask(base, "GET", "/jobs/../chiku-state/ghumr-test-1.json")[0] == 404


def test_a_body_that_is_not_an_object_is_refused(bridge: Any) -> None:  # noqa: F811
    _module, base = bridge
    assert post(base, ["job_id"])[0] == 400
