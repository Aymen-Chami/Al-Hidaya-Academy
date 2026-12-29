"""Imports students and attendance from the school's workbook (Principal only)."""

from collections import defaultdict
from datetime import timedelta
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError
from app.models import attendance_t, classes_t, students_t, users_t
from app.models.enums import CAN_TEACH_ROLES, AttendanceStatus, Period
from app.models.user import teacher_label
from app.services.attendance_xlsx import Workbook, split_name
from app.services.engine import queries as q
from app.services.engine.attendance import absence_key
from app.services.engine.classes import create_class
from app.services.engine.enrollments import staff_enroll
from app.services.engine.people import create_student
from app.services.engine.tx import Actor, EngineTx, first_time

NEW_CLASS_CAPACITY = 20
SIMILAR = 0.85


def _key(first: str, last: str) -> str:
    return " ".join(f"{first} {last}".lower().split())


async def _students_by_name(session: AsyncSession) -> dict[str, list[int]]:
    found = defaultdict(list)
    for s in await session.execute(select(students_t.c.id, students_t.c.first_name, students_t.c.last_name)):
        found[_key(s.first_name, s.last_name)].append(s.id)
    return found


def similar_names(names: set[str]) -> list[list[str]]:
    """Pairs that differ by a letter or two: often one child spelled two ways."""
    ordered = sorted(names)[:600]
    return [
        [a, b]
        for i, a in enumerate(ordered)
        for b in ordered[i + 1 :]
        if abs(len(a) - len(b)) <= 3 and SequenceMatcher(None, a.lower(), b.lower()).ratio() > SIMILAR
    ][:30]


async def preview(session: AsyncSession, book: Workbook) -> dict[str, Any]:
    """What the workbook holds, matched to classes (by the teacher's name and the period) and students."""
    known = await _students_by_name(session)
    classes = (
        await session.execute(
            select(
                classes_t.c.id,
                classes_t.c.name,
                classes_t.c.period,
                users_t.c.first_name,
                users_t.c.last_name,
                users_t.c.display_name,
            ).outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
        )
    ).all()
    tables = []
    for t in book.tables:
        match = [
            c.id
            for c in classes
            if c.period == t.period
            and c.first_name
            and t.sheet.lower()
            in (c.first_name.lower(), (c.display_name or "").lower(), f"{c.first_name} {c.last_name}".lower())
        ]
        students = []
        for s in t.students:
            first, last = split_name(s["name"])
            ids = known.get(_key(first, last), [])
            state = "new" if not ids else "known" if len(ids) == 1 else "ambiguous"
            students.append({"first_name": first, "last_name": last, "state": state, "marks": s["marks"]})
        tables.append(
            {
                "sheet": t.sheet,
                "period": t.period,
                "class_id": match[0] if len(match) == 1 else None,
                "students": students,
            }
        )
    return {
        "tables": tables,
        "classes": [
            {
                "id": c.id,
                "name": c.name,
                "period": c.period,
                "teacher": teacher_label(c.first_name, c.last_name, c.display_name) if c.first_name else None,
            }
            for c in classes
        ],
        "hidden_rows": book.hidden_rows,
        "unknown_marks": book.unknown_marks,
        "similar_names": similar_names({s["name"] for t in book.tables for s in t.students}),
    }


async def _teacher_for(tx: EngineTx, sheet: str, period: Period) -> int | None:
    """The one teacher whose name is the sheet's title, if they're free in that period."""
    name = sheet.lower()
    busy = select(classes_t.c.id).where(classes_t.c.teacher_id == users_t.c.id, classes_t.c.period == period)
    ids = (
        await tx.session.execute(
            select(users_t.c.id).where(
                users_t.c.role.in_(CAN_TEACH_ROLES),
                users_t.c.is_active.is_(True),
                (func.lower(users_t.c.first_name) == name) | (func.lower(users_t.c.display_name) == name),
                ~busy.exists(),
            )
        )
    ).scalars()
    found = list(ids)
    return found[0] if len(found) == 1 else None


async def run_import(tx: EngineTx, actor: Actor, tables: list[dict[str, Any]]) -> dict[str, Any]:
    """Creates missing students, enrolls them, and adds their marks. Marks already in the app are never
    changed, so importing the same workbook twice does nothing new. A student who can't be enrolled
    (class full, another class that period) is skipped and reported; the rest go in. No emails."""
    known = await _students_by_name(tx.session)
    last_day = clock.school_today()
    result = {"classes_created": 0, "students_created": 0, "enrolled": 0, "marks_added": 0, "skipped": []}
    rows = []
    for t in tables:
        class_id = t["class_id"]
        if class_id is None:
            class_id = await create_class(
                tx,
                actor,
                name=f"{t['sheet']}, {t['period'].label}"[:120],
                description="",
                period=t["period"],
                capacity=max(NEW_CLASS_CAPACITY, len(t["students"])),
                teacher_id=await _teacher_for(tx, t["sheet"], t["period"]),
                published=False,
            )
            result["classes_created"] += 1
        else:
            cls = await q.require_class(tx, class_id)
            if cls["period"] != t["period"]:
                raise DomainError(
                    "WRONG_PERIOD", f"{cls['name']} isn't a {t['period'].label} class. Choose another.", status_code=422
                )
        for s in t["students"]:
            name = f"{s['first_name']} {s['last_name']}"

            def skip(reason: str, *, name: str = name, sheet: str = t["sheet"], period: Period = t["period"]) -> None:
                result["skipped"].append(f"{name} ({sheet}, {period.label}): {reason}")

            ids = known[_key(s["first_name"], s["last_name"])]
            if len(ids) > 1:
                skip("more than one child has this name.")
                continue
            if not ids:
                ids.append(
                    await create_student(
                        tx, actor, family_id=None, first_name=s["first_name"], last_name=s["last_name"]
                    )
                )
                result["students_created"] += 1
            student_id = ids[0]
            if await q.active_in_class(tx, student_id, class_id) is None:
                try:
                    await staff_enroll(tx, actor, class_id=class_id, student_id=student_id, notify=False)
                except DomainError as exc:  # raised before anything is written
                    skip(exc.message)
                    continue
                result["enrolled"] += 1
            for day, status in s["marks"].items():
                if day > last_day:
                    continue
                rows.append(
                    {
                        "student_id": student_id,
                        "class_id": class_id,
                        "day": day,
                        "status": status,
                        "marked_by": actor.id,
                        "updated_at": clock.utcnow(),
                    }
                )
                if status == AttendanceStatus.ABSENT and day >= last_day - timedelta(days=1):
                    await first_time(tx, absence_key(student_id, day))  # imported marks don't alert parents
    # The same child can't appear twice for one class and day in a single statement.
    unique = list({(r["student_id"], r["class_id"], r["day"]): r for r in rows}.values())
    for i in range(0, len(unique), 1000):
        stmt = pg_insert(attendance_t).values(unique[i : i + 1000]).on_conflict_do_nothing()
        result["marks_added"] += len((await tx.session.execute(stmt.returning(attendance_t.c.id))).all())
    tx.audit(actor, "attendance.imported", "import", None, **{**result, "skipped": len(result["skipped"])})
    return result
