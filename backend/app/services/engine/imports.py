"""Imports students and attendance from Excel (Principal only): the school's attendance workbook, or a
student list such as the one the app makes."""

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
from app.services.engine.people import create_student, link_to_family
from app.services.engine.tx import Actor, EngineTx, first_time
from app.services.queries.community import day_off
from app.services.students_xlsx import StudentList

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


async def _people(session: AsyncSession) -> tuple[dict[str, list[dict]], dict[str, int]]:
    """Children by name, each with their parent's email, and active accounts by email."""
    known = defaultdict(list)
    rows = await session.execute(
        select(
            students_t.c.id, students_t.c.first_name, students_t.c.last_name, students_t.c.family_id, users_t.c.email
        ).outerjoin(users_t, users_t.c.id == students_t.c.family_id)
    )
    for s in rows:
        known[_key(s.first_name, s.last_name)].append(
            {"id": s.id, "family_id": s.family_id, "email": s.email, "new": False}
        )
    accounts = await session.execute(select(users_t.c.email, users_t.c.id).where(users_t.c.is_active.is_(True)))
    return known, {a.email: a.id for a in accounts}


def _match(known: dict[str, list[dict]], s: dict[str, Any]) -> tuple[str, dict | None]:
    """Which child a row means. Two children can share a name, so the parent's email decides when it's
    there, or the number in a list made by the app. A name that belongs to another family is never guessed at."""
    same_name = known[_key(s["first_name"], s["last_name"])]
    if exact := [c for c in same_name if s["number"] and c["id"] == s["number"]]:
        return "known", exact[0]
    if s["email"]:
        found = [c for c in same_name if c["email"] == s["email"]] or [c for c in same_name if c["email"] is None]
        if not found and any(not c["new"] for c in same_name):
            return "other_family", None
    else:
        found = same_name
    if len(found) > 1:
        return "ambiguous", None
    return ("known", found[0]) if found else ("new", None)


async def _preview_groups(session: AsyncSession, listed: StudentList, classes: list) -> list[dict[str, Any]]:
    known, accounts = await _people(session)
    groups = []
    for (name, period), rows in listed.groups.items():
        match = [c.id for c in classes if c.name.lower() == name.lower() and period in (None, c.period)]
        students = []
        for s in rows:
            state, child = _match(known, s)
            links = False
            if state in ("new", "known"):
                links = s["email"] in accounts and (child is None or child["family_id"] is None)
                if child is None:
                    child = {"id": None, "family_id": None, "email": None, "new": True}
                    known[_key(s["first_name"], s["last_name"])].append(child)
                child["email"] = child["email"] or s["email"]
                if links:
                    child["family_id"] = accounts[s["email"]]
                if child["new"]:
                    state = "new"
            students.append({**s, "state": state, "links": links})
        groups.append(
            {
                "class_name": name,
                "period": period,
                "class_id": match[0] if len(match) == 1 else None,
                "students": students,
            }
        )
    return sorted(groups, key=lambda g: (not g["class_name"], g["period"] or "", g["class_name"].lower()))


async def preview(session: AsyncSession, book: Workbook, listed: StudentList | None) -> dict[str, Any]:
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
        ] or [c.id for c in classes if c.period == t.period and c.name[:31].strip().lower() == t.sheet.lower()]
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
        "groups": await _preview_groups(session, listed, classes) if listed else [],
        "without_class": listed.without_class if listed else 0,
        "classes": [
            {
                "id": c.id,
                "name": c.name,
                "period": c.period,
                "teacher": teacher_label(c.first_name, c.last_name, c.display_name) if c.first_name else None,
            }
            for c in classes
        ],
        "hidden_rows": listed.hidden_rows if listed else book.hidden_rows,
        "unknown_marks": book.unknown_marks,
        "similar_names": similar_names(
            {f"{s['first_name']} {s['last_name']}" for g in listed.groups.values() for s in g}
            if listed
            else {s["name"] for t in book.tables for s in t.students}
        ),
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
    marked_days = {day for t in tables for s in t["students"] for day in s["marks"]}
    closed = {day: off for day in sorted(marked_days) if (off := await day_off(tx.session, day))}
    result["skipped"] += [f"{d:%B} {d.day}: no class that day ({off})." for d, off in closed.items()]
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
                if day > last_day or day in closed:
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


async def import_students(tx: EngineTx, actor: Actor, groups: list[dict[str, Any]]) -> dict[str, Any]:
    """Adds the children of a student list, connects them to the parent account with that email, and puts
    them in their classes, approved. Nothing is removed, a child who already has a family keeps it, and a
    row that can't be used is skipped and reported. Uploading the same list twice does nothing new. No emails."""
    known, accounts = await _people(tx.session)
    result = {"classes_created": 0, "students_created": 0, "enrolled": 0, "linked": 0, "skipped": []}
    for g in groups:
        class_id = g["class_id"]
        if class_id is not None:
            await q.require_class(tx, class_id)
        elif g["class_name"]:
            if g["period"] is None:
                raise DomainError("NO_PERIOD", f"Choose a period for {g['class_name']}.", status_code=422)
            class_id = await create_class(
                tx,
                actor,
                name=g["class_name"],
                description="",
                period=g["period"],
                capacity=max(NEW_CLASS_CAPACITY, len(g["students"])),
                teacher_id=None,
                published=False,
            )
            result["classes_created"] += 1
        where = f" ({g['class_name']})" if g["class_name"] else ""
        for s in g["students"]:
            name = f"{s['first_name']} {s['last_name']}{where}"
            state, child = _match(known, s)
            if state == "ambiguous":
                result["skipped"].append(f"{name}: more than one child has this name.")
                continue
            if state == "other_family":
                result["skipped"].append(f"{name}: a child with this name belongs to another parent's account.")
                continue
            family_id = accounts.get(s["email"])
            if child is None:
                child = {
                    "id": await create_student(
                        tx, actor, family_id=family_id, first_name=s["first_name"], last_name=s["last_name"]
                    ),
                    "family_id": family_id,
                    "email": s["email"],
                    "new": True,
                }
                known[_key(s["first_name"], s["last_name"])].append(child)
                result["students_created"] += 1
                result["linked"] += family_id is not None
            elif child["family_id"] is None and family_id is not None:
                await link_to_family(tx, actor, child["id"], family_id)
                child["family_id"] = family_id
                result["linked"] += 1
            child["email"] = child["email"] or s["email"]
            if class_id is None or await q.active_in_class(tx, child["id"], class_id) is not None:
                continue
            try:
                await staff_enroll(tx, actor, class_id=class_id, student_id=child["id"], notify=False)
            except DomainError as exc:  # raised before anything is written
                result["skipped"].append(f"{name}: {exc.message}")
                continue
            result["enrolled"] += 1
    tx.audit(actor, "students.imported", "import", None, **{**result, "skipped": len(result["skipped"])})
    return result
