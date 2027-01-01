"""The weekly newsletter: what each class covered on Sunday. Teachers write it by the end of
Monday, and families get it on Tuesday morning."""

from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError
from app.models import classes_t, enrollments_t, newsletters_t, students_t, users_t
from app.models.enums import ACTIVE_STATUSES, ADMIN_ROLES, GROWTH, Role
from app.models.user import teacher_label
from app.services.engine.progress import require_teaching
from app.services.engine.tx import Actor, EngineTx, first_time
from app.services.queries.community import PUBLISH_HOUR
from app.services.queries.home import value_weeks
from app.services.queries.newsletter import newsletter_status

MONDAY, TUESDAY, WEDNESDAY = range(3)


def last_sunday(today: date) -> date:
    return today - timedelta(days=(today.weekday() + 1) % 7)


async def save_newsletter(
    tx: EngineTx, actor: Actor, class_id: int, sunday: date, covered: str, homework: str | None
) -> None:
    await require_teaching(tx, actor, class_id)
    if last_sunday(sunday) != sunday or sunday > clock.school_today() + timedelta(days=7):
        raise DomainError("INVALID_WEEK", "Choose a Sunday, no later than the coming one.", status_code=422)
    now = clock.utcnow()
    values = {"covered": covered, "homework": homework, "updated_at": now}
    stmt = pg_insert(newsletters_t).values(
        class_id=class_id, sunday=sunday, author_id=actor.id, created_at=now, **values
    )
    if actor.role not in ADMIN_ROLES:  # staff correcting a teacher's newsletter doesn't make it theirs
        values["author_id"] = actor.id
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["class_id", "sunday"], set_=values))
    tx.audit(actor, "newsletter.saved", "class", class_id, sunday=sunday.isoformat())


async def remind_teachers(tx: EngineTx) -> int:
    """On Monday morning, one email to each teacher who still owes a newsletter for last Sunday.
    It can still go out on Tuesday before families get theirs, in case the server was down; nobody gets it twice."""
    now = clock.school_now()
    if (now.weekday(), now.hour >= PUBLISH_HOUR) not in ((MONDAY, True), (TUESDAY, False)):
        return 0
    sunday = last_sunday(now.date())
    missing: dict[int, list[str]] = {}
    for c in await newsletter_status(tx.session, sunday, teacher_id=None):
        if c["missing"]:
            missing.setdefault(c["teacher"]["id"], []).append(c["name"])
    sent = 0
    for t in await tx.session.execute(
        select(users_t.c.id, users_t.c.email, users_t.c.first_name).where(
            users_t.c.id.in_(missing), users_t.c.is_active.is_(True)
        )
    ):
        if not await first_time(tx, f"newsletter:{sunday}:{t.id}"):
            continue
        tx.email(
            t.email,
            "newsletter_reminder",
            first_name=t.first_name,
            sunday=f"{sunday:%B} {sunday.day}",
            classes=missing[t.id],
        )
        sent += 1
    return sent


async def email_newsletters(tx: EngineTx) -> int:
    """On Tuesday morning, one email per family with what was covered on Sunday in the periods their own
    children attend, naming the child under each.

    Newsletters written later are in the app only. Runs through Wednesday after downtime."""
    now = clock.school_now()
    if now.weekday() not in (TUESDAY, WEDNESDAY) or now.hour < PUBLISH_HOUR:
        return 0
    sunday = last_sunday(now.date())
    teacher = users_t.alias("teacher")
    rows = await tx.session.execute(
        select(
            users_t.c.id,
            users_t.c.email,
            users_t.c.first_name,
            students_t.c.first_name.label("child"),
            classes_t.c.id.label("class_id"),
            classes_t.c.name,
            classes_t.c.period,
            newsletters_t.c.covered,
            newsletters_t.c.homework,
            teacher.c.first_name.label("t_first"),
            teacher.c.last_name.label("t_last"),
            teacher.c.display_name.label("t_display"),
        )
        .join(students_t, students_t.c.family_id == users_t.c.id)
        .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
        .join(classes_t, classes_t.c.id == enrollments_t.c.class_id)
        .join(newsletters_t, newsletters_t.c.class_id == classes_t.c.id)
        .outerjoin(teacher, teacher.c.id == newsletters_t.c.author_id)
        .where(
            newsletters_t.c.sunday == sunday,
            enrollments_t.c.status.in_(ACTIVE_STATUSES),
            users_t.c.is_active.is_(True),
        )
        .order_by(users_t.c.id, classes_t.c.period, classes_t.c.id, students_t.c.id)
    )
    families: dict[int, dict] = {}
    for r in rows:
        family = families.setdefault(r.id, {"email": r.email, "first_name": r.first_name, "classes": {}})
        entry = family["classes"].setdefault(
            r.class_id,
            {
                "name": r.name,
                "period": r.period.label,
                "children": [],
                "covered": r.covered,
                "homework": r.homework,
                "teacher": teacher_label(r.t_first, r.t_last, r.t_display) if r.t_first else None,
            },
        )
        entry["children"].append(r.child)
    value = GROWTH[(await value_weeks(tx.session, sunday))[0]["value"]]
    sent = 0
    for family_id, family in families.items():
        if await first_time(tx, f"family-newsletter:{sunday}:{family_id}"):
            tx.email(
                family["email"],
                "weekly_newsletter",
                first_name=family["first_name"],
                sunday=f"{sunday:%B} {sunday.day}",
                classes=list(family["classes"].values()),
                value=value,
            )
            sent += 1
    return sent


async def email_staff_copy(tx: EngineTx) -> int:
    """At the same time as the families', one email with every class's newsletter to the Principal and to teachers
    who have a class, without children's names. Each can turn theirs off on the Newsletter page."""
    now = clock.school_now()
    if now.weekday() not in (TUESDAY, WEDNESDAY) or now.hour < PUBLISH_HOUR:
        return 0
    sunday = last_sunday(now.date())
    written = [c for c in await newsletter_status(tx.session, sunday, teacher_id=None) if c["covered"]]
    if not written:
        return 0
    classes = [
        {
            "name": c["name"],
            "period": c["period"].label,
            "teacher": c["teacher"]["label"] if c["teacher"] else None,
            "covered": c["covered"],
            "homework": c["homework"],
            "children": [],
        }
        for c in written
    ]
    value, u = GROWTH[(await value_weeks(tx.session, sunday))[0]["value"]], users_t.c
    teaching = select(classes_t.c.teacher_id).where(classes_t.c.teacher_id.is_not(None))
    stmt = select(u.id, u.email, u.first_name).where(
        u.is_active.is_(True), u.newsletter_copy.is_(True), or_(u.role == Role.PRINCIPAL, u.id.in_(teaching))
    )
    sent = 0
    for r in await tx.session.execute(stmt.order_by(u.id)):
        if await first_time(tx, f"staff-newsletter:{sunday}:{r.id}"):
            day = f"{sunday:%B} {sunday.day}"
            tx.email(r.email, "staff_newsletter", first_name=r.first_name, sunday=day, classes=classes, value=value)
            sent += 1
    return sent
