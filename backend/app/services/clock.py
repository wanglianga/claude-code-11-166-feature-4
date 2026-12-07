"""Simulated clock and global intervention settings.

The whole internship workflow is driven by a simulated minute clock stored in
the database so it advances persistently across requests and tests. Nothing
prefills outcomes: every claim / contact / measure is stamped with the clock
value at the moment it really happens, and waiting / first-response / labour
metrics are derived afterwards from those stamps.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Setting

CLOCK_KEY = "sim_clock_minute"
MODE_KEY = "responsibility_mode"          # fixed / pool
SLA_KEY = "first_response_sla_minutes"    # target first-response window
READ_KEY = "pool_read_minutes"            # background-reading cost per pool case
HANDLE_KEY = "handle_minutes"             # handling cost per case

DEFAULTS = {
    CLOCK_KEY: "0",
    MODE_KEY: "fixed",
    SLA_KEY: "90",
    READ_KEY: "5",
    HANDLE_KEY: "10",
}


def _get_raw(db: Session, key: str) -> str | None:
    row = db.get(Setting, key)
    return row.value if row is not None else None


def get_setting(db: Session, key: str) -> str:
    val = _get_raw(db, key)
    return val if val is not None else DEFAULTS[key]


def get_int(db: Session, key: str) -> int:
    return int(get_setting(db, key))


def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=str(value)))
    else:
        row.value = str(value)


def now_minute(db: Session) -> int:
    return get_int(db, CLOCK_KEY)


def advance(db: Session, minutes: int) -> int:
    """Move the simulated clock forward. It only ever moves forward."""
    if minutes < 0:
        raise ValueError("模拟时钟只能向前推进")
    current = now_minute(db)
    target = current + minutes
    set_setting(db, CLOCK_KEY, str(target))
    return target


def set_clock(db: Session, minute: int) -> int:
    """Absolute set used by reset/test helpers; still refuses to go backwards."""
    if minute < now_minute(db):
        raise ValueError("模拟时钟不能回拨")
    set_setting(db, CLOCK_KEY, str(minute))
    return minute


def responsibility_mode(db: Session) -> str:
    return get_setting(db, MODE_KEY)


def set_responsibility_mode(db: Session, mode: str) -> None:
    if mode not in ("fixed", "pool"):
        raise ValueError("责任组织方式必须是 fixed 或 pool")
    set_setting(db, MODE_KEY, mode)


def sla_minutes(db: Session) -> int:
    return get_int(db, SLA_KEY)


def read_minutes(db: Session) -> int:
    return get_int(db, READ_KEY)


def handle_minutes(db: Session) -> int:
    return get_int(db, HANDLE_KEY)
