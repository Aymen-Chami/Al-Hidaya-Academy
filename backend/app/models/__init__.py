from app.models.attendance import AttendanceRecord, YearArchive
from app.models.auth import EmailCode, UserSession
from app.models.communication import (
    Announcement,
    AssistantQuestion,
    MessageThread,
    Newsletter,
    ReminderSent,
    SchoolAnswer,
    SchoolInfo,
    ThreadMessage,
    ThreadRead,
)
from app.models.enrollment import Enrollment, WaitlistEntry
from app.models.outbox import AuditEvent, OutboxEmail
from app.models.progress import ClassSkill, PointRedemption, SkillEntry, StarAward, TeacherComment
from app.models.school_class import SchoolClass
from app.models.student import Student, StudentSafety
from app.models.tuition import FamilyPlan, Payment, TuitionCharge, TuitionSettings
from app.models.user import User

# Core table handles, used by the enrollment engine and read queries (no ORM identity map involved).
users_t = User.__table__
students_t = Student.__table__
classes_t = SchoolClass.__table__
enrollments_t = Enrollment.__table__
waitlist_t = WaitlistEntry.__table__
sessions_t = UserSession.__table__
email_codes_t = EmailCode.__table__
outbox_t = OutboxEmail.__table__
audit_t = AuditEvent.__table__
attendance_t = AttendanceRecord.__table__
archives_t = YearArchive.__table__
safety_t = StudentSafety.__table__
announcements_t = Announcement.__table__
school_info_t = SchoolInfo.__table__
tuition_settings_t = TuitionSettings.__table__
family_plans_t = FamilyPlan.__table__
charges_t = TuitionCharge.__table__
payments_t = Payment.__table__
skills_t = ClassSkill.__table__
skill_entries_t = SkillEntry.__table__
comments_t = TeacherComment.__table__
stars_t = StarAward.__table__
redemptions_t = PointRedemption.__table__
threads_t = MessageThread.__table__
messages_t = ThreadMessage.__table__
thread_reads_t = ThreadRead.__table__
newsletters_t = Newsletter.__table__
reminders_sent_t = ReminderSent.__table__
answers_t = SchoolAnswer.__table__
assistant_questions_t = AssistantQuestion.__table__

__all__ = [
    "Announcement",
    "AssistantQuestion",
    "AttendanceRecord",
    "AuditEvent",
    "ClassSkill",
    "EmailCode",
    "Enrollment",
    "FamilyPlan",
    "MessageThread",
    "Newsletter",
    "OutboxEmail",
    "Payment",
    "PointRedemption",
    "ReminderSent",
    "SchoolAnswer",
    "SchoolClass",
    "SchoolInfo",
    "SkillEntry",
    "StarAward",
    "Student",
    "StudentSafety",
    "TeacherComment",
    "ThreadMessage",
    "ThreadRead",
    "TuitionCharge",
    "TuitionSettings",
    "User",
    "UserSession",
    "WaitlistEntry",
    "YearArchive",
    "announcements_t",
    "answers_t",
    "archives_t",
    "assistant_questions_t",
    "attendance_t",
    "audit_t",
    "charges_t",
    "classes_t",
    "comments_t",
    "email_codes_t",
    "enrollments_t",
    "family_plans_t",
    "messages_t",
    "newsletters_t",
    "outbox_t",
    "payments_t",
    "redemptions_t",
    "reminders_sent_t",
    "safety_t",
    "school_info_t",
    "sessions_t",
    "skill_entries_t",
    "skills_t",
    "stars_t",
    "students_t",
    "thread_reads_t",
    "threads_t",
    "tuition_settings_t",
    "users_t",
    "waitlist_t",
]
