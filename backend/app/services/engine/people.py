"""Children (students) and accounts (users). Changes that free seats go through promotion."""

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, bad_request, not_found
from app.core.security import hash_token, new_token
from app.models import (
    attendance_t,
    classes_t,
    comments_t,
    email_changes_t,
    enrollments_t,
    redemptions_t,
    safety_t,
    sessions_t,
    skill_entries_t,
    stars_t,
    students_t,
    users_t,
    waitlist_t,
)
from app.models.enums import ACTIVE_STATUSES, CAN_TEACH_ROLES, Role
from app.services.engine import queries as q
from app.services.engine.promotion import promote
from app.services.engine.tx import Actor, EngineTx

# ---------------------------------------------------------------- students


async def create_student(tx: EngineTx, actor: Actor, *, family_id: int | None, first_name: str, last_name: str) -> int:
    if family_id is not None:
        family = (await tx.session.execute(select(users_t.c.id).where(users_t.c.id == family_id))).first()
        if family is None:
            raise DomainError("INVALID_FAMILY", "That family account doesn't exist.", status_code=422)
    student_id = (
        await tx.session.execute(
            insert(students_t)
            .values(
                family_id=family_id,
                first_name=first_name,
                last_name=last_name,
                created_by=actor.id,
                created_at=clock.utcnow(),
            )
            .returning(students_t.c.id)
        )
    ).scalar_one()
    tx.audit(actor, "student.created", "student", student_id, family_id=family_id)
    return student_id


async def update_student(
    tx: EngineTx, actor: Actor, student_id: int, changes: dict[str, Any], *, as_staff: bool
) -> None:
    await q.require_student(tx, student_id, actor=None if as_staff else actor)
    allowed = ("first_name", "last_name", "family_id") if as_staff else ("first_name", "last_name")
    values = {k: v for k, v in changes.items() if k in allowed}
    if values.get("family_id") is not None:
        family = (await tx.session.execute(select(users_t.c.id).where(users_t.c.id == values["family_id"]))).first()
        if family is None:
            raise DomainError("INVALID_FAMILY", "That family account doesn't exist.", status_code=422)
    if values:
        await tx.session.execute(update(students_t).where(students_t.c.id == student_id).values(**values))
        tx.audit(actor, "student.updated", "student", student_id, fields=sorted(values))


async def _has_school_records(tx: EngineTx, student_id: int) -> bool:
    for table in (attendance_t, stars_t, redemptions_t, comments_t, skill_entries_t):
        found = select(table.c.student_id).where(table.c.student_id == student_id).limit(1)
        if (await tx.session.execute(found)).first():
            return True
    return False


async def family_remove_student(tx: EngineTx, actor: Actor, student_id: int) -> bool:
    """A parent removes their child. Without school records that happens at once (True). With records
    it becomes a request for the Principal (False), so attendance and progress can't be erased by a parent."""
    await q.require_student(tx, student_id, actor=actor)
    if not await _has_school_records(tx, student_id):
        await delete_student(tx, actor, student_id, as_staff=False)
        return True
    stmt = update(students_t).where(students_t.c.id == student_id, students_t.c.removal_requested_at.is_(None))
    await tx.session.execute(stmt.values(removal_requested_at=clock.utcnow()))
    tx.audit(actor, "student.removal_requested", "student", student_id)
    return False


async def cancel_removal(tx: EngineTx, actor: Actor, student_id: int) -> None:
    await q.require_student(tx, student_id, actor=actor)
    await tx.session.execute(update(students_t).where(students_t.c.id == student_id).values(removal_requested_at=None))
    tx.audit(actor, "student.removal_cancelled", "student", student_id)


async def decide_removal(tx: EngineTx, actor: Actor, student_id: int, *, approve: bool) -> None:
    pending = select(students_t.c.id).where(
        students_t.c.id == student_id, students_t.c.removal_requested_at.is_not(None)
    )
    if (await tx.session.execute(pending)).first() is None:
        raise not_found("Request")
    student = await q.require_student(tx, student_id)
    if approve:
        await delete_student(tx, actor, student_id, as_staff=True)
    else:
        await tx.session.execute(
            update(students_t).where(students_t.c.id == student_id).values(removal_requested_at=None)
        )
        tx.audit(actor, "student.removal_declined", "student", student_id)
    tx.email(student.family_email, "removal_decided", student_name=student.name, approved=approve)


async def link_to_family(tx: EngineTx, actor: Actor, student_id: int, family_id: int) -> None:
    """Gives a child without a parent account (a walk-in or one imported from Excel) to a family.

    If the parent already added the same child, the two become one: the school's record stays, and
    takes over the other's classes in periods where it has none, and its safety information."""
    student = await q.require_student(tx, student_id)
    if student.family_id is not None:
        raise DomainError("ALREADY_LINKED", f"{student.name} already belongs to a family account.")
    same_name = select(students_t.c.id).where(
        students_t.c.family_id == family_id,
        func.lower(students_t.c.first_name) == student.first_name.lower(),
        func.lower(students_t.c.last_name) == student.last_name.lower(),
    )
    duplicate = (await tx.session.execute(same_name)).scalars().first()
    if duplicate is not None:
        if await _has_school_records(tx, duplicate):
            raise DomainError(
                "BOTH_HAVE_RECORDS",
                f"This family already has a {student.name} with attendance or progress of their own, so they can't "
                "be joined automatically.",
            )
        mine = enrollments_t.alias("mine")
        busy = select(mine.c.id).where(
            mine.c.student_id == student_id,
            (mine.c.class_id == enrollments_t.c.class_id)
            | ((mine.c.period == enrollments_t.c.period) & mine.c.status.in_(ACTIVE_STATUSES)),
        )
        await tx.session.execute(
            update(enrollments_t)
            .where(enrollments_t.c.student_id == duplicate, ~busy.exists())
            .values(student_id=student_id)
        )
        # Whatever the child is now enrolled in, they no longer wait for.
        now_in = select(enrollments_t.c.class_id).where(
            enrollments_t.c.student_id == student_id, enrollments_t.c.status.in_(ACTIVE_STATUSES)
        )
        await tx.session.execute(
            delete(waitlist_t).where(waitlist_t.c.student_id == student_id, waitlist_t.c.class_id.in_(now_in))
        )
        has_safety = select(safety_t.c.student_id).where(safety_t.c.student_id == student_id)
        if (await tx.session.execute(has_safety)).first() is None:
            await tx.session.execute(
                update(safety_t).where(safety_t.c.student_id == duplicate).values(student_id=student_id)
            )
        await delete_student(tx, actor, duplicate, as_staff=True)
    await update_student(tx, actor, student_id, {"family_id": family_id}, as_staff=True)
    tx.audit(actor, "student.linked", "student", student_id, family_id=family_id, merged_id=duplicate)


async def save_safety(tx: EngineTx, actor: Actor, student_id: int, values: dict[str, Any], *, as_staff: bool) -> None:
    await q.require_student(tx, student_id, actor=None if as_staff else actor)
    values = {**values, "updated_at": clock.utcnow()}
    stmt = pg_insert(safety_t).values(student_id=student_id, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["student_id"], set_=values))
    # Health details stay out of the audit log.
    tx.audit(actor, "student.safety_saved", "student", student_id)


async def delete_student(tx: EngineTx, actor: Actor, student_id: int, *, as_staff: bool) -> None:
    """Removes a child with all their enrollments, waitlist entries and attendance; freed seats are refilled."""
    await q.require_student(tx, student_id, actor=None if as_staff else actor)
    freed = (
        (
            await tx.session.execute(
                select(enrollments_t.c.class_id).where(
                    enrollments_t.c.student_id == student_id, enrollments_t.c.status.in_(ACTIVE_STATUSES)
                )
            )
        )
        .scalars()
        .all()
    )
    await tx.session.execute(delete(enrollments_t).where(enrollments_t.c.student_id == student_id))
    await tx.session.execute(delete(waitlist_t).where(waitlist_t.c.student_id == student_id))
    await tx.session.execute(delete(attendance_t).where(attendance_t.c.student_id == student_id))
    await tx.session.execute(delete(students_t).where(students_t.c.id == student_id))
    await promote(tx, freed)
    tx.audit(actor, "student.deleted", "student", student_id, freed_class_ids=list(freed))


# ---------------------------------------------------------------- users (Principal only)


async def create_user(
    tx: EngineTx,
    actor: Actor,
    *,
    email: str,
    first_name: str,
    last_name: str,
    display_name: str | None,
    phone: str | None,
    role: Role,
    send_invite: bool,
) -> int:
    """Creates an account ahead of time (no password). The person activates it through the normal
    sign-up flow with this email and keeps the role chosen here."""
    exists = (await tx.session.execute(select(users_t.c.id).where(users_t.c.email == email))).first()
    if exists:
        raise DomainError("EMAIL_TAKEN", "An account with this email already exists.")
    now = clock.utcnow()
    user_id = (
        await tx.session.execute(
            insert(users_t)
            .values(
                email=email,
                first_name=first_name,
                last_name=last_name,
                display_name=display_name,
                phone=phone,
                role=role,
                created_at=now,
                updated_at=now,
            )
            .returning(users_t.c.id)
        )
    ).scalar_one()
    if send_invite:
        tx.email(email, "account_invite", first_name=first_name, role=role.value)
    tx.audit(actor, "user.created", "user", user_id, role=role.value)
    return user_id


async def _active_principals_other_than(tx: EngineTx, user_id: int) -> int:
    return (
        await tx.session.execute(
            select(func.count()).where(
                users_t.c.role == Role.PRINCIPAL, users_t.c.is_active.is_(True), users_t.c.id != user_id
            )
        )
    ).scalar_one()


async def update_user(tx: EngineTx, actor: Actor, user_id: int, changes: dict[str, Any]) -> None:
    user = (await tx.session.execute(select(users_t).where(users_t.c.id == user_id))).mappings().first()
    if user is None:
        raise not_found("User")
    values = {
        k: v
        for k, v in changes.items()
        if k in ("first_name", "last_name", "display_name", "phone", "role", "is_active")
    }
    new_role = values.get("role", user["role"])
    new_active = values.get("is_active", user["is_active"])

    stops_being_principal = (
        user["role"] == Role.PRINCIPAL and user["is_active"] and (new_role != Role.PRINCIPAL or not new_active)
    )
    if stops_being_principal and await _active_principals_other_than(tx, user_id) == 0:
        raise DomainError("LAST_PRINCIPAL", "There must always be at least one active Principal.")

    if not new_active or new_role not in CAN_TEACH_ROLES:
        # They can no longer teach: free up any classes they were teaching.
        await tx.session.execute(
            update(classes_t)
            .where(classes_t.c.teacher_id == user_id)
            .values(teacher_id=None, teacher_locked=False, updated_at=clock.utcnow())
        )
    if not new_active:
        await tx.session.execute(delete(sessions_t).where(sessions_t.c.user_id == user_id))

    if values:
        values["updated_at"] = clock.utcnow()
        await tx.session.execute(update(users_t).where(users_t.c.id == user_id).values(**values))
    tx.audit(actor, "user.updated", "user", user_id, changes={k: v for k, v in values.items() if k != "updated_at"})


EMAIL_CHANGE_DAYS = 7


async def _require_free_email(tx: EngineTx, email: str) -> None:
    if (await tx.session.execute(select(users_t.c.id).where(users_t.c.email == email))).first():
        raise DomainError("EMAIL_TAKEN", "Another account already uses this email.")


async def change_email(tx: EngineTx, actor: Actor, user_id: int, email: str) -> None:
    """Asks the new address to confirm; until then the old one keeps working. The current address again
    cancels a change that's waiting. Someone who hasn't signed up yet is simply invited at the new address,
    because signing up confirms it."""
    user = (await tx.session.execute(select(users_t).where(users_t.c.id == user_id))).first()
    if user is None:
        raise not_found("User")
    c = email_changes_t
    waiting = (await tx.session.execute(delete(c).where(c.c.user_id == user_id).returning(c.c.new_email))).first()
    if email == user.email:
        if waiting:
            tx.audit(actor, "user.email_change_cancelled", "user", user_id)
        return
    await _require_free_email(tx, email)
    if user.password_hash is None:
        values = {"email": email, "updated_at": clock.utcnow()}
        await tx.session.execute(update(users_t).where(users_t.c.id == user_id).values(**values))
        if user.is_active:
            tx.email(email, "account_invite", first_name=user.first_name, role=user.role.value)
        tx.audit(actor, "user.email_changed", "user", user_id, before=user.email, after=email)
        return
    token = new_token()
    expires = clock.utcnow() + timedelta(days=EMAIL_CHANGE_DAYS)
    values = {"user_id": user_id, "new_email": email, "token_hash": hash_token(token), "expires_at": expires}
    await tx.session.execute(insert(c).values(**values))
    tx.email(email, "email_change", first_name=user.first_name, code=token, days=EMAIL_CHANGE_DAYS)
    tx.audit(actor, "user.email_change_requested", "user", user_id, before=user.email, after=email)


async def confirm_email(tx: EngineTx, token: str) -> str:
    """The link sent to the new address was used: from now on it's the one to log in with. Signs the person
    out everywhere and tells the old address."""
    c = email_changes_t
    found = (
        await tx.session.execute(
            delete(c).where(c.c.token_hash == hash_token(token), c.c.expires_at > clock.utcnow()).returning(c)
        )
    ).first()
    if found is None:
        raise bad_request(
            "INVALID_TOKEN", "This link has expired or was already used. Ask the Principal for a new one."
        )
    await _require_free_email(tx, found.new_email)
    user = (await tx.session.execute(select(users_t).where(users_t.c.id == found.user_id))).one()
    now = clock.utcnow()
    values = {"email": found.new_email, "email_verified_at": now, "updated_at": now}
    await tx.session.execute(update(users_t).where(users_t.c.id == user.id).values(**values))
    await tx.session.execute(delete(sessions_t).where(sessions_t.c.user_id == user.id))
    tx.email(user.email, "email_changed", first_name=user.first_name)
    actor = Actor(id=user.id, role=user.role)
    tx.audit(actor, "user.email_changed", "user", user.id, before=user.email, after=found.new_email)
    return found.new_email


async def revoke_sessions(tx: EngineTx, actor: Actor, user_id: int) -> None:
    exists = (await tx.session.execute(select(users_t.c.id).where(users_t.c.id == user_id))).first()
    if exists is None:
        raise not_found("User")
    await tx.session.execute(delete(sessions_t).where(sessions_t.c.user_id == user_id))
    tx.audit(actor, "user.sessions_revoked", "user", user_id)
