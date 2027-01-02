from enum import StrEnum

import sqlalchemy as sa


class Role(StrEnum):
    FAMILY = "family"
    TEACHER = "teacher"
    MANAGEMENT = "management"
    PRINCIPAL = "principal"


ADMIN_ROLES = frozenset({Role.MANAGEMENT, Role.PRINCIPAL})
PRINCIPAL_ROLES = frozenset({Role.PRINCIPAL})
# Must also enter a code from their email when they log in.
LOGIN_CODE_ROLES = ADMIN_ROLES
TEACHER_ROLES = frozenset({Role.TEACHER})
# Who may be assigned as a class's teacher (only Role.TEACHER may self-claim).
CAN_TEACH_ROLES = frozenset({Role.TEACHER, Role.MANAGEMENT, Role.PRINCIPAL})


class Period(StrEnum):
    ONE = "1"
    TWO = "2"
    THREE = "3"
    # "All Periods": a year-long bucket that doesn't compete with the regular periods.
    YEAR = "year"

    @property
    def label(self) -> str:
        return "All Periods" if self is Period.YEAR else f"Period {self.value}"


class EnrollmentStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# Statuses that hold a seat and count toward the one-class-per-period rule.
ACTIVE_STATUSES = (EnrollmentStatus.PENDING, EnrollmentStatus.APPROVED)


class EnrollmentSource(StrEnum):
    FAMILY = "family"
    STAFF = "staff"
    WAITLIST = "waitlist"


class AttendanceStatus(StrEnum):
    ON_TIME = "on_time"
    TARDY = "tardy"
    ABSENT = "absent"
    OTHER = "other"  # e.g. no class that day; staff-only


# What families are shown.
FAMILY_ATTENDANCE_STATUSES = (AttendanceStatus.ON_TIME, AttendanceStatus.TARDY, AttendanceStatus.ABSENT)


class TuitionPlan(StrEnum):
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"


class PaymentMethod(StrEnum):
    CASH = "cash"
    ZELLE = "zelle"
    PAYPAL = "paypal"
    CARD = "card"
    CHECK = "check"
    OTHER = "other"


class StarReason(StrEnum):
    """The school's six values, which spell GROWTH, and what stars were given for before them."""

    GRACE = "grace"
    RESPECT = "respect"
    RESPONSIBILITY = "responsibility"
    EXCELLENCE = "excellence"
    PATIENCE = "patience"
    BROTHERHOOD = "brotherhood"
    BEHAVIOR = "behavior"
    CLASSWORK = "classwork"


GROWTH = {
    StarReason.GRACE: "Give Grace",
    StarReason.RESPECT: "Respect Others",
    StarReason.RESPONSIBILITY: "Own Your Responsibilities",
    StarReason.EXCELLENCE: "Work Toward Excellence",
    StarReason.PATIENCE: "Take Time to Grow",
    StarReason.BROTHERHOOD: "Help One Another",
}


class Audience(StrEnum):
    FAMILIES = "families"
    STAFF = "staff"
    EVERYONE = "everyone"


class EventKind(StrEnum):
    NO_CLASS = "no_class"
    EXAM = "exam"
    EVENT = "event"


class ItemKind(StrEnum):
    HELP = "help"
    BRING = "bring"


class ThreadKind(StrEnum):
    TEACHER = "teacher"  # to one teacher; the Principal can read it
    SCHOOL = "school"  # a question for the Principal


class CodePurpose(StrEnum):
    SIGNUP = "signup"
    LOGIN = "login"
    PASSWORD_RESET = "password_reset"  # noqa: S105 — not a secret


def db_enum(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    """VARCHAR + named CHECK constraint (not a native PG enum), storing the enum *values*."""
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
