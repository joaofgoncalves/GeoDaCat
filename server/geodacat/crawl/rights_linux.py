"""What Linux lets a process do (ADR 9). Landlock needs no administrator, and what a process has
given up neither it nor its helpers get back.

Reading stays possible everywhere. The numbers are those of the kernel's `landlock.h`. The three
calls have the same numbers on every processor.
"""

import ctypes
import os
import sys
from pathlib import Path

assert sys.platform == "linux"

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446
ASK_VERSION, RULE_PATH = 1, 1
NO_NEW_PRIVILEGES = 38
# Writing files (1), and everything that makes, moves or removes one (4 to 12).
CHANGES = 1 << 1 | sum(1 << bit for bit in range(4, 13))
WRITE_FILE, MOVE, TRUNCATE = 1 << 1, 1 << 13, 1 << 14
LISTEN_AND_CONNECT = 0b11
SOCKETS_AND_SIGNALS = 0b11


class Rules(ctypes.Structure):
    _fields_ = (("files", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scope", ctypes.c_uint64))


class Place(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = (("allowed", ctypes.c_uint64), ("folder", ctypes.c_int32))


libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long


def call(number: int, *values: object) -> int:
    done = int(libc.syscall(ctypes.c_long(number), *values))
    if done < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return done


def level() -> int:
    """How much this kernel can forbid. 0 when it knows nothing of it or may not use it."""
    try:
        return call(CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(ASK_VERSION))
    except OSError:
        return 0


def give_up_writing(workshop: Path | None, may_connect: bool) -> bool:
    """Afterwards the kernel refuses every change outside of our own folder, whatever a library
    tries, and connections too unless they are needed. False when it cannot do that."""
    known = level()
    if known == 0:
        return False
    files = CHANGES | (MOVE if known >= 2 else 0) | (TRUNCATE if known >= 3 else 0)
    rules = Rules(
        files=files,
        net=LISTEN_AND_CONNECT if known >= 4 and not may_connect else 0,
        scope=SOCKETS_AND_SIGNALS if known >= 6 else 0,
    )
    size = 8 if known < 4 else 16 if known < 6 else 24  # as much as the kernel knows
    ruleset = call(CREATE_RULESET, ctypes.byref(rules), ctypes.c_size_t(size), ctypes.c_uint32(0))
    try:
        if workshop is not None:
            allow(ruleset, workshop, files)
        allow(ruleset, Path("/dev/null"), files & (WRITE_FILE | TRUNCATE))
        if libc.prctl(NO_NEW_PRIVILEGES, 1, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "The process cannot give up its rights.")
        call(RESTRICT_SELF, ctypes.c_int(ruleset), ctypes.c_uint32(0))
    finally:
        os.close(ruleset)
    return True


def allow(ruleset: int, place: Path, rights: int) -> None:
    folder = os.open(place, os.O_PATH | os.O_CLOEXEC)
    try:
        rule = Place(allowed=rights, folder=folder)
        call(
            ADD_RULE, ctypes.c_int(ruleset), ctypes.c_int(RULE_PATH), ctypes.byref(rule),
            ctypes.c_uint32(0),
        )  # fmt: skip
    finally:
        os.close(folder)
