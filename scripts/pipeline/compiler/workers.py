"""Bound the upstream builder via Ninja 1.13's standard GNU make jobserver."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@contextmanager
def builder_jobserver(root: Path, workers: int) -> Iterator[str]:
    # The jobserver protocol gives the child one implicit slot.
    slots = max(0, workers - 1)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        from uuid import uuid4

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateSemaphoreW
        create.argtypes = (
            wintypes.LPVOID,
            wintypes.LONG,
            wintypes.LONG,
            wintypes.LPCWSTR,
        )
        create.restype = wintypes.HANDLE
        name = f"maple-{uuid4().hex}"
        handle = create(None, slots, max(1, slots), name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield f"-j --jobserver-auth={name}"
        finally:
            kernel.CloseHandle(wintypes.HANDLE(handle))
    else:
        fifo = root / "jobserver"
        os.mkfifo(fifo, 0o600)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        try:
            os.write(fd, b"+" * slots)
            yield f"-j --jobserver-auth=fifo:{fifo}"
        finally:
            os.close(fd)
