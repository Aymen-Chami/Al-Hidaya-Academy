from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import announcements_t, classes_t, enrollments_t, safety_t, students_t, users_t
from app.models.enums import ACTIVE_STATUSES, Audience, Role


async def get_safety(session: AsyncSession, student_id: int) -> dict | None:
    row = (await session.execute(select(safety_t).where(safety_t.c.student_id == student_id))).mappings().first()
    return dict(row) if row else None


async def class_safety(session: AsyncSession, class_id: int, *, teacher_id: int | None) -> list[dict] | None:
    """Every current student with their safety information; None if missing or not this teacher's class."""
    cls = select(classes_t.c.id).where(classes_t.c.id == class_id)
    if teacher_id is not None:
        cls = cls.where(classes_t.c.teacher_id == teacher_id)
    if (await session.execute(cls)).first() is None:
        return None
    rows = await session.execute(
        select(
            students_t.c.id,
            students_t.c.first_name.label("first"),
            students_t.c.last_name.label("last"),
            users_t.c.first_name.label("p_first"),
            users_t.c.last_name.label("p_last"),
            users_t.c.phone,
            safety_t,
        )
        .select_from(students_t)
        .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
        .outerjoin(users_t, users_t.c.id == students_t.c.family_id)
        .outerjoin(safety_t, safety_t.c.student_id == students_t.c.id)
        .where(enrollments_t.c.class_id == class_id, enrollments_t.c.status.in_(ACTIVE_STATUSES))
        .order_by(students_t.c.last_name, students_t.c.first_name)
    )
    return [
        {
            "student_id": r["id"],
            "first_name": r["first"],
            "last_name": r["last"],
            "parent": {"name": f"{r['p_first']} {r['p_last']}", "phone": r["phone"]} if r["p_first"] else None,
            "safety": dict(r) if r["student_id"] else None,
        }
        for r in rows.mappings()
    ]


async def removal_requests(session: AsyncSession) -> list[dict]:
    rows = await session.execute(
        select(students_t, users_t.c.first_name.label("p_first"), users_t.c.last_name.label("p_last"), users_t.c.email)
        .join(users_t, users_t.c.id == students_t.c.family_id)
        .where(students_t.c.removal_requested_at.is_not(None))
        .order_by(students_t.c.removal_requested_at)
    )
    return [
        {
            "student_id": r.id,
            "first_name": r.first_name,
            "last_name": r.last_name,
            "family_name": f"{r.p_first} {r.p_last}",
            "family_email": r.email,
            "requested_at": r.removal_requested_at,
        }
        for r in rows
    ]


async def unlinked_students(session: AsyncSession) -> list[dict]:
    """Children without a parent account, with any family that added a child of the same name."""
    rows = (
        await session.execute(
            select(
                students_t.c.id,
                students_t.c.first_name,
                students_t.c.last_name,
                func.string_agg(classes_t.c.name, ", ").label("classes"),
            )
            .outerjoin(
                enrollments_t,
                (enrollments_t.c.student_id == students_t.c.id) & enrollments_t.c.status.in_(ACTIVE_STATUSES),
            )
            .outerjoin(classes_t, classes_t.c.id == enrollments_t.c.class_id)
            .where(students_t.c.family_id.is_(None))
            .group_by(students_t.c.id)
            .order_by(students_t.c.last_name, students_t.c.first_name)
        )
    ).all()
    walk_in = students_t.alias("walk_in")
    suggestions: dict[int, list[dict]] = {}
    for s in await session.execute(
        select(walk_in.c.id.label("walk_in"), users_t.c.id, users_t.c.first_name, users_t.c.last_name, users_t.c.email)
        .join(
            students_t,
            (func.lower(students_t.c.first_name) == func.lower(walk_in.c.first_name))
            & (func.lower(students_t.c.last_name) == func.lower(walk_in.c.last_name)),
        )
        .join(users_t, users_t.c.id == students_t.c.family_id)
        .where(walk_in.c.family_id.is_(None))
    ):
        ref = {"id": s.id, "name": f"{s.first_name} {s.last_name}", "email": s.email}
        suggestions.setdefault(s.walk_in, []).append(ref)
    return [
        {
            "student_id": r.id,
            "first_name": r.first_name,
            "last_name": r.last_name,
            "classes": r.classes or "",
            "suggestions": suggestions.get(r.id, []),
        }
        for r in rows
    ]


def in_audience(audience: Audience):
    """Active accounts an announcement reaches. Families = anyone with a child, staff included."""
    family = select(students_t.c.id).where(students_t.c.family_id == users_t.c.id).exists()
    staff = users_t.c.role != Role.FAMILY
    who = {Audience.FAMILIES: family, Audience.STAFF: staff, Audience.EVERYONE: or_(family, staff)}[audience]
    return users_t.c.is_active.is_(True) & who


async def audience_counts(session: AsyncSession) -> dict[str, int]:
    return {
        a.value: (await session.execute(select(func.count()).select_from(users_t).where(in_audience(a)))).scalar_one()
        for a in Audience
    }


async def announcements_for(session: AsyncSession, user_id: int, *, is_admin: bool) -> list[dict]:
    """The latest announcements meant for this person; those who post them see them all."""
    stmt = select(announcements_t).order_by(announcements_t.c.id.desc()).limit(50)
    if not is_admin:
        mine = [
            a
            for a in Audience
            if (await session.execute(select(users_t.c.id).where(users_t.c.id == user_id, in_audience(a)))).first()
        ]
        stmt = stmt.where(announcements_t.c.audience.in_(mine))
    return [dict(r) for r in (await session.execute(stmt)).mappings()]
