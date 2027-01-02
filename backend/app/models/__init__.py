from app.models.attendance import AttendanceRecord, YearArchive
from app.models.auth import EmailChange, EmailCode, UserSession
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
from app.models.community import (
    AbsenceReport,
    ChecklistItem,
    ChecklistTick,
    EnrollmentChange,
    EventSheet,
    FollowUpDone,
    FollowUpSettings,
    HomeStar,
    HomeworkDone,
    PaymentNotice,
    PortalSettings,
    PortalVisit,
    SchoolEvent,
    SheetItem,
    SheetSignup,
    TeacherPay,
    TeacherThanks,
    TimeEntry,
    TimesheetAccess,
    ValueWeek,
)
from app.models.enrollment import Enrollment, WaitlistEntry
from app.models.outbox import AuditEvent, OutboxEmail
from app.models.progress import ClassSkill, PointRedemption, SkillEntry, StarAward, TeacherComment
from app.models.school_class import SchoolClass
from app.models.student import Student, StudentSafety
from app.models.tuition import (
    FamilyParents,
    FamilyPlan,
    Payment,
    ReceiptAddress,
    StudentPlan,
    TuitionCharge,
    TuitionSettings,
)
from app.models.user import User

# Core table handles, used by the enrollment engine and read queries (no ORM identity map involved).
users_t = User.__table__
students_t = Student.__table__
classes_t = SchoolClass.__table__
enrollments_t = Enrollment.__table__
waitlist_t = WaitlistEntry.__table__
sessions_t = UserSession.__table__
email_codes_t = EmailCode.__table__
email_changes_t = EmailChange.__table__
outbox_t = OutboxEmail.__table__
audit_t = AuditEvent.__table__
attendance_t = AttendanceRecord.__table__
archives_t = YearArchive.__table__
safety_t = StudentSafety.__table__
announcements_t = Announcement.__table__
school_info_t = SchoolInfo.__table__
tuition_settings_t = TuitionSettings.__table__
family_plans_t = FamilyPlan.__table__
student_plans_t = StudentPlan.__table__
charges_t = TuitionCharge.__table__
payments_t = Payment.__table__
receipt_addresses_t = ReceiptAddress.__table__
family_parents_t = FamilyParents.__table__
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
absence_reports_t = AbsenceReport.__table__
enrollment_changes_t = EnrollmentChange.__table__
follow_up_settings_t = FollowUpSettings.__table__
follow_ups_done_t = FollowUpDone.__table__
portal_settings_t = PortalSettings.__table__
portal_visits_t = PortalVisit.__table__
checklist_items_t = ChecklistItem.__table__
checklist_ticks_t = ChecklistTick.__table__
homework_done_t = HomeworkDone.__table__
value_weeks_t = ValueWeek.__table__
home_stars_t = HomeStar.__table__
teacher_thanks_t = TeacherThanks.__table__
payment_notices_t = PaymentNotice.__table__
school_events_t = SchoolEvent.__table__
event_sheets_t = EventSheet.__table__
sheet_signups_t = SheetSignup.__table__
sheet_items_t = SheetItem.__table__
teacher_pay_t = TeacherPay.__table__
time_entries_t = TimeEntry.__table__
timesheet_access_t = TimesheetAccess.__table__

__all__ = [
    "AbsenceReport",
    "Announcement",
    "AssistantQuestion",
    "AttendanceRecord",
    "AuditEvent",
    "ChecklistItem",
    "ChecklistTick",
    "ClassSkill",
    "EmailChange",
    "EmailCode",
    "Enrollment",
    "EnrollmentChange",
    "EventSheet",
    "FamilyPlan",
    "FollowUpDone",
    "FollowUpSettings",
    "HomeStar",
    "HomeworkDone",
    "MessageThread",
    "Newsletter",
    "OutboxEmail",
    "Payment",
    "PaymentNotice",
    "PointRedemption",
    "PortalSettings",
    "PortalVisit",
    "ReminderSent",
    "SchoolAnswer",
    "SchoolClass",
    "SchoolEvent",
    "SchoolInfo",
    "SheetItem",
    "SheetSignup",
    "SkillEntry",
    "StarAward",
    "Student",
    "StudentPlan",
    "StudentSafety",
    "TeacherComment",
    "TeacherPay",
    "TeacherThanks",
    "ThreadMessage",
    "ThreadRead",
    "TimeEntry",
    "TimesheetAccess",
    "TuitionCharge",
    "TuitionSettings",
    "User",
    "UserSession",
    "ValueWeek",
    "WaitlistEntry",
    "YearArchive",
    "absence_reports_t",
    "announcements_t",
    "answers_t",
    "archives_t",
    "assistant_questions_t",
    "attendance_t",
    "audit_t",
    "charges_t",
    "checklist_items_t",
    "checklist_ticks_t",
    "classes_t",
    "comments_t",
    "email_changes_t",
    "email_codes_t",
    "enrollment_changes_t",
    "enrollments_t",
    "event_sheets_t",
    "family_parents_t",
    "family_plans_t",
    "follow_up_settings_t",
    "follow_ups_done_t",
    "home_stars_t",
    "homework_done_t",
    "messages_t",
    "newsletters_t",
    "outbox_t",
    "payment_notices_t",
    "payments_t",
    "portal_settings_t",
    "portal_visits_t",
    "receipt_addresses_t",
    "redemptions_t",
    "reminders_sent_t",
    "safety_t",
    "school_events_t",
    "school_info_t",
    "sessions_t",
    "sheet_items_t",
    "sheet_signups_t",
    "skill_entries_t",
    "skills_t",
    "stars_t",
    "student_plans_t",
    "students_t",
    "teacher_pay_t",
    "teacher_thanks_t",
    "thread_reads_t",
    "threads_t",
    "time_entries_t",
    "timesheet_access_t",
    "tuition_settings_t",
    "users_t",
    "value_weeks_t",
    "waitlist_t",
]
