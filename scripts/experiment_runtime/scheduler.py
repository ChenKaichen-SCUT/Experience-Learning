"""One coordinator per workspace. Admit in manifest order and drain admitted calls on errors."""

import asyncio
import json
import os
import re
import threading
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

_active = None


def publish_bytes(path, data):
    """Publish a complete file exactly once, even if multiple threads finish together."""
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as f:
                tmp = Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.link(tmp, path)
            if os.name != "nt":
                fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        except FileExistsError:
            pass
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
    if path.read_bytes() != data:
        raise ValueError("Different immutable record: " + path.name)


def immutable(path, value):
    # Field order matters when a later prompt embeds the saved object as JSON text.
    publish_bytes(
        path, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    )
    return value


@contextmanager
def sole_owner(root):
    """The OS releases the lock even if the coordinator process is killed."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / "controller.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as err:
                raise RuntimeError("Another experiment coordinator is active") from err
        else:
            import fcntl

            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as err:
                raise RuntimeError("Another experiment coordinator is active") from err
        yield


async def ordered(items, run, limit):
    """Overlap only ready siblings. Publish in input order, settle siblings before raising."""
    items = list(items)
    work = iter(enumerate(items))
    results = [None] * len(items)
    errors = []

    async def worker():
        while not errors:
            entry = next(work, None)
            if entry is None:
                return
            idx, item = entry
            try:
                results[idx] = await run(item)
            except BaseException as err:  # noqa: BLE001 -- rethrow after all admitted siblings have settled
                errors.append(err)

    if limit < 1:
        raise ValueError("A positive worker count is required")
    drained = asyncio.gather(*(worker() for _ in range(min(len(items), limit))))
    try:
        await asyncio.shield(drained)
    except asyncio.CancelledError:
        errors.append(asyncio.CancelledError())
        await asyncio.shield(drained)
        raise
    if errors:
        raise errors[0]
    return results


class Runtime:
    def __init__(self, directory, *, transport=None, serial=False):
        self.directory = directory
        self.transport = transport
        self.sessions = 1 if serial else 2
        self.independent = 1 if serial else 4
        self.api_limit = 1 if serial else 4
        self.api = threading.BoundedSemaphore(self.api_limit)
        self.gpu = asyncio.Semaphore(1)
        self.graders = asyncio.Semaphore(1 if serial else 2)
        self.lock = threading.Lock()
        self.keys = {}
        self.foreign_reservations = None
        self.counts = Counter()
        self.peak = Counter()
        self.events = []

    @contextmanager
    def track(self, lane, ident, queued):
        start = time.monotonic()
        with self.lock:
            self.counts[lane] += 1
            self.peak[lane] = max(self.peak[lane], self.counts[lane])
        try:
            yield
        finally:
            with self.lock:
                end = time.monotonic()
                self.counts[lane] -= 1
                self.events.append((lane, ident, queued, start, end))

    @contextmanager
    def request_key(self, ident):
        # Cache hits and colliding IDs wait outside the global paid-request semaphore.
        with self.lock:
            lock, users = self.keys.get(ident, (threading.Lock(), 0))
            self.keys[ident] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self.lock:
                lock, users = self.keys[ident]
                if users == 1:
                    del self.keys[ident]
                else:
                    self.keys[ident] = (lock, users - 1)

    async def session_group(self, arms, run):
        async def one(arm):
            with self.track("session", arm, time.monotonic()):
                return await run(arm)

        return await ordered(arms, one, self.sessions)

    async def pair(self, control, candidate):
        async def one(factory):
            return await factory()

        return await ordered((control, candidate), one, min(self.independent, 2))

    async def scalar(self, ident, operation):
        queued = time.monotonic()
        async with self.gpu:
            with self.track("search", ident, queued):
                pending = asyncio.ensure_future(operation())
                try:
                    return await asyncio.shield(pending)
                except asyncio.CancelledError:
                    await asyncio.shield(pending)
                    raise

    async def grade(self, ident, operation):
        queued = time.monotonic()
        async with self.graders:
            with self.track("grade", ident, queued):
                return await operation()


def current():
    if _active is None:
        raise RuntimeError("Open a study with the shared coordinator first")
    return _active


@contextmanager
def coordinator(root, study, *, transport=None, serial=False):
    global _active
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", study):
        raise ValueError("Invalid study name")
    root = Path(root).resolve()
    directory = (root / study).resolve()
    if directory.parent != root or _active is not None:
        raise RuntimeError("Study must have a separate working directory")
    with sole_owner(root):
        directory.mkdir(exist_ok=True)
        _active = Runtime(directory, transport=transport, serial=serial)
        try:
            yield _active
        finally:
            _active = None
