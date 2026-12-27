"""One JSON object per line, both ways, between the service and its talking process.

`call` waits for an answer, `tell` does not. What is told is handled in order, on the reading
thread; what is asked is answered from a small pool, so a slow answer never blocks the rest. The
pipe belongs to the two processes alone: no port, nothing another program could connect to.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from typing import IO, Any

log = logging.getLogger(__name__)

ANSWER_S = 5.0
WORKERS = 4

Handler = Callable[..., Any]


class PipeError(RuntimeError):
    """The other side is gone, too slow, or could not do it."""


class Pipe:
    def __init__(
        self, reader: IO[bytes], writer: IO[bytes], handlers: Mapping[str, Handler], name: str
    ) -> None:
        self._reader, self._writer = reader, writer
        self._handlers = dict(handlers)
        self._pool = ThreadPoolExecutor(WORKERS, name)
        self._lock = threading.Lock()
        self._asked: dict[int, Future[Any]] = {}
        self._next = 0
        self._gone = False

    def tell(self, do: str, *args: Any) -> None:
        """Nobody waits; a pipe that is gone is not the caller's problem."""
        with contextlib.suppress(PipeError):
            self._write({"tell": do, "args": args})

    def call(self, do: str, *args: Any, timeout: float = ANSWER_S) -> Any:
        answer: Future[Any] = Future()
        with self._lock:
            self._next += 1
            number = self._next
            self._asked[number] = answer
        try:
            self._write({"ask": do, "id": number, "args": args})
            return answer.result(timeout)
        except TimeoutError as slow:
            msg = f"no answer to {do} in {timeout:.0f} s"
            raise PipeError(msg) from slow
        finally:
            with self._lock:
                self._asked.pop(number, None)

    def run(self) -> None:
        """Reads until the other side closes its end; everybody still waiting is then told."""
        try:
            for line in self._reader:
                try:
                    self._take(json.loads(line))
                except Exception:  # one bad line must not end the talk
                    log.warning("a message on the voice's pipe could not be read", exc_info=True)
        except (OSError, ValueError):
            pass  # closed underneath us
        finally:
            self.close()

    def close(self) -> None:
        with self._lock:
            self._gone = True
            waiting, self._asked = list(self._asked.values()), {}
        for answer in waiting:
            if not answer.done():
                answer.set_exception(PipeError("the other side is gone"))
        with contextlib.suppress(OSError, ValueError):
            self._writer.close()
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ inside

    def _write(self, message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False, default=str).encode() + b"\n"
        try:
            with self._lock:
                if self._gone:
                    msg = "the other side is gone"
                    raise PipeError(msg)
                self._writer.write(line)
                self._writer.flush()
        except (OSError, ValueError) as failure:
            msg = "the other side is gone"
            raise PipeError(msg) from failure

    def _take(self, message: dict[str, Any]) -> None:
        if "answer" in message:
            with self._lock:
                waiting = self._asked.get(message["answer"])
            if waiting is not None and not waiting.done():
                if "error" in message:
                    waiting.set_exception(PipeError(str(message["error"])))
                else:
                    waiting.set_result(message.get("value"))
        elif "tell" in message:
            self._handlers[message["tell"]](*message.get("args", ()))
        elif "ask" in message:
            with contextlib.suppress(RuntimeError):  # closing down
                self._pool.submit(self._answer, message)

    def _answer(self, message: dict[str, Any]) -> None:
        reply: dict[str, Any] = {"answer": message["id"]}
        try:
            reply["value"] = self._handlers[message["ask"]](*message.get("args", ()))
        except Exception as failure:
            log.warning("could not do %s", message.get("ask"), exc_info=True)
            reply["error"] = f"{type(failure).__name__}: {failure}"
        with contextlib.suppress(PipeError):
            self._write(reply)
