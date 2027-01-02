"""The words of every email. Each template renders (subject, plain text) from the params stored in the outbox;
`layout.py` makes the designed version from the same words."""

from collections.abc import Callable
from typing import Any

from app.core.config import get_settings
from app.services.notify.layout import render_html
from app.services.notify.rich_text import to_plain

SIGNATURE = "\n\n— Al Hidayah Academy Sunday School"

# Params removed from the outbox row once the email is sent (never keep codes around).
SECRET_PARAMS = {"code"}


def _signup_code(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Your Al Hidayah Academy verification code: {p['code']}",
        f"Your verification code is {p['code']}.\n\n"
        f"Enter it on the sign-up page to continue. It expires in {p['ttl_minutes']} minutes.\n"
        "If you didn't ask for this, you can ignore this email." + SIGNATURE,
    )


def _reset_code(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Your Al Hidayah Academy password reset code: {p['code']}",
        f"Your password reset code is {p['code']}. It expires in {p['ttl_minutes']} minutes.\n\n"
        "If you didn't ask to reset your password, you can ignore this email — your password is unchanged." + SIGNATURE,
    )


def _account_exists(p: dict[str, Any]) -> tuple[str, str]:
    return (
        "You already have an Al Hidayah Academy account",
        "Someone (hopefully you) tried to sign up with this email address, but it already has an account.\n\n"
        f"You can log in at {get_settings().app_base_url}, or use “Forgot password” if you can't remember it."
        + SIGNATURE,
    )


def _account_invite(p: dict[str, Any]) -> tuple[str, str]:
    return (
        "You've been invited to the Al Hidayah Academy sign-up system",
        f"Assalamu alaikum {p['first_name']},\n\n"
        f"An account has been prepared for you with the role: {p['role']}.\n"
        f"To activate it, go to {get_settings().app_base_url} and sign up with this email address "
        "— we'll send you a verification code, then you'll choose a password." + SIGNATURE,
    )


def _email_change(p: dict[str, Any]) -> tuple[str, str]:
    return (
        "Confirm your new email for Al Hidayah Academy",
        f"Assalamu alaikum {p['first_name']},\n\nThe Principal entered this address as your new email for the "
        "school's app. To start using it, open this link and press Confirm:\n"
        f"{get_settings().app_base_url}/#/confirm-email?token={p.get('code', '')}\n\n"
        f"The link works for {p['days']} days. Until then, keep logging in with your old email. Your password stays "
        "the same. If you didn't expect this, you can ignore it and nothing changes." + SIGNATURE,
    )


def _email_changed(p: dict[str, Any]) -> tuple[str, str]:
    return (
        "Your email for Al Hidayah Academy was changed",
        f"Assalamu alaikum {p['first_name']},\n\nYou now log in to the school's app with your new email address, and "
        "the school writes to you there. This address isn't used any more. If you didn't ask for this, please "
        "contact the school right away." + SIGNATURE,
    )


def _enrollment_approved(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Approved: {p['student_name']} — {p['class_name']}",
        f"Good news! {p['student_name']}'s enrollment in {p['class_name']} ({p['period_label']}) has been approved."
        + SIGNATURE,
    )


def _enrollment_rejected(p: dict[str, Any]) -> tuple[str, str]:
    reason = f"\n\nReason: {p['reason']}" if p.get("reason") else ""
    return (
        f"Not approved: {p['student_name']} — {p['class_name']}",
        f"{p['student_name']}'s enrollment request for {p['class_name']} ({p['period_label']}) was not approved."
        f"{reason}\n\nIf you think this is a mistake, please contact the school office." + SIGNATURE,
    )


def _waitlist_promoted(p: dict[str, Any]) -> tuple[str, str]:
    lines = [
        f"A seat opened up: {p['student_name']} moved off the waitlist into {p['class_name']} ({p['period_label']})."
    ]
    if p.get("from_class_name"):
        lines.append(f"Because this was a higher choice, they were moved out of {p['from_class_name']}.")
    lines.append(
        "This enrollment is already approved."
        if p.get("status") == "approved"
        else "This enrollment is pending until the school approves it."
    )
    if p.get("pruned"):
        lines.append(
            "They were also taken off these lower-ranked waitlists in the same period: " + ", ".join(p["pruned"]) + "."
        )
    return (f"Off the waitlist: {p['student_name']} — {p['class_name']}", "\n\n".join(lines) + SIGNATURE)


def _enrollment_removed(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Removed from class: {p['student_name']} — {p['class_name']}",
        f"The school removed {p['student_name']} from {p['class_name']} ({p['period_label']}).\n\n"
        "Please contact the school office if you have questions." + SIGNATURE,
    )


def _class_changed(p: dict[str, Any]) -> tuple[str, str]:
    with_teacher = f" with {p['teacher']}" if p["teacher"] else ""
    return (
        f"New class for {p['student_name']}: {p['class_name']}",
        f"{p['student_name']} is now in {p['class_name']} ({p['period_label']}){with_teacher}, "
        f"instead of {p['old_class']}.\n\n"
        "Attendance, stars, levels and comments so far are all kept. You don't need to do anything." + SIGNATURE,
    )


def _class_cancelled(p: dict[str, Any]) -> tuple[str, str]:
    what = "waitlist entry" if p.get("waitlisted") else "enrollment"
    return (
        f"Class cancelled: {p['class_name']}",
        f"{p['class_name']} ({p['period_label']}) has been removed from the schedule, so "
        f"{p['student_name']}'s {what} for it was cancelled.\n\n"
        f"You can choose another class at {get_settings().app_base_url}." + SIGNATURE,
    )


def _login_code(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Your Al Hidayah Academy login code: {p['code']}",
        f"Your login code is {p['code']}. It expires in {p['ttl_minutes']} minutes.\n\n"
        "If you aren't logging in right now, someone else knows your password. Please change it." + SIGNATURE,
    )


def _absence_alert(p: dict[str, Any]) -> tuple[str, str]:
    lines = "\n".join(f"- {c['student']}: {', '.join(c['classes'])}" for c in p["children"])
    names = " and ".join(c["student"] for c in p["children"])
    return (
        f"Marked absent on {p['day']}: {names}",
        f"Assalamu alaikum {p['first_name']},\n\nOn {p['day']}, we marked absent:\n{lines}\n\n"
        "If you knew about this, there's nothing to do. If you expected them to be in class, please contact the "
        "school right away.\n\nNext time, you can tell us ahead: "
        f"{get_settings().app_base_url}/#/absences" + SIGNATURE,
    )


def _weekly_newsletter(p: dict[str, Any]) -> tuple[str, str]:
    parts = []
    for c in p["classes"]:
        practice = f"\nTo practice: {c['homework']}" if c["homework"] else ""
        by = f" ({c['teacher']})" if c["teacher"] else ""
        who = ", ".join(c["children"])
        parts.append(f"{c['period']}: {c['name']}{by}\nFor {who}\n{c['covered']}{practice}")
    at_home = ""
    if p.get("value"):  # emails queued by an older version don't have it
        at_home = (
            f"\n\nOur value this week: {p['value']}\nOn your Home page there's a question to ask your child and "
            f"something small to try together: {get_settings().app_base_url}/#/home"
        )
    return (
        f"This week at Sunday School: {p['sunday']}",
        f"Assalamu alaikum {p['first_name']},\n\nHere's what your children covered on Sunday, {p['sunday']}.\n\n"
        + "\n\n".join(parts)
        + at_home
        + SIGNATURE,
    )


def _staff_newsletter(p: dict[str, Any]) -> tuple[str, str]:
    parts = []
    for c in p["classes"]:
        practice = f"\nTo practice: {c['homework']}" if c["homework"] else ""
        by = f" ({c['teacher']})" if c["teacher"] else ""
        parts.append(f"{c['period']}: {c['name']}{by}\n{c['covered']}{practice}")
    page = f"{get_settings().app_base_url}/#/newsletter"
    return (
        f"What every class covered: {p['sunday']}",
        f"Assalamu alaikum {p['first_name']},\n\nHere's what every class covered on Sunday, {p['sunday']}. "
        f"The value this week is: {p['value']}.\n\n"
        + "\n\n".join(parts)
        + f"\n\nDon't want this email? Turn it off on the Newsletter page: {page}"
        + SIGNATURE,
    )


def _announcement(p: dict[str, Any]) -> tuple[str, str]:
    body = to_plain(p["body"])
    if "class_name" not in p:
        return (f"{p['title']} (Al Hidayah Academy)", body + SIGNATURE)
    note = f"\n\nSent by {p['sender']} to the families of {p['class_name']}. To answer, send a message in the app."
    return (f"{p['title']} ({p['class_name']}, Al Hidayah Academy)", body + note + SIGNATURE)


def _removal_decided(p: dict[str, Any]) -> tuple[str, str]:
    if p["approved"]:
        body = f"As you asked, {p['student_name']} was removed from the school's system, with their records."
    else:
        body = (
            f"We've kept {p['student_name']} in the school's system for now. Please message the Principal in the "
            "app if you'd like to talk about it."
        )
    return (f"About your request to remove {p['student_name']}", body + SIGNATURE)


def _payment_reminder(p: dict[str, Any]) -> tuple[str, str]:
    lines = "\n".join(f"- {c['label']}: {c['amount']}, due {c['due_date']}" for c in p["charges"])
    intro = "We haven't recorded your Sunday School tuition yet:" if p["due_now"] else "Your tuition is due soon:"
    total = f"\nTotal: {p['total']}" if len(p["charges"]) > 1 else ""
    how = f"\n\nHow to pay:\n{p['instructions']}" if p.get("instructions") else ""
    return (
        f"Tuition reminder: {p['total']} {'due' if p['due_now'] else 'due soon'}",
        f"Assalamu alaikum {p['first_name']},\n\n{intro}\n{lines}{total}{how}\n\n"
        "If you've already paid, thank you. Press “I sent a payment” on your Payments page, and these reminders "
        "will pause while we check. If paying is difficult right now, please talk to us. "
        f"Your payments: {get_settings().app_base_url}/#/my-payments" + SIGNATURE,
    )


def _payment_not_found(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"We couldn't find your payment for {p['label']}",
        f"Assalamu alaikum {p['first_name']},\n\nThank you for telling us you sent {p['amount']} for {p['label']}. "
        "We looked, and it hasn't reached us. Please check that it went through, or reply in the app with "
        "the details so we can look again: "
        f"{get_settings().app_base_url}/#/messages" + SIGNATURE,
    )


def _event_cancelled(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"Cancelled: {p['title']}",
        f"Assalamu alaikum {p['first_name']},\n\nThank you for offering to help with {p['title']} on {p['day']}. "
        "It's no longer planned, so there's nothing you need to do or bring." + SIGNATURE,
    )


def _event_reminder(p: dict[str, Any]) -> tuple[str, str]:
    lines = "\n".join(f"- {i}" for i in p["items"])
    return (
        f"Tomorrow: {p['title']}",
        f"Assalamu alaikum {p['first_name']},\n\nThank you for helping with {p['title']} tomorrow, {p['day']}. "
        f"You signed up for:\n{lines}\n\n"
        f"If you can't make it, please take your name off so someone else can step in: "
        f"{get_settings().app_base_url}/#/events" + SIGNATURE,
    )


def _pay_entered(p: dict[str, Any]) -> tuple[str, str]:
    # No amount here: email can be read by others, the app can't.
    return (
        f"Your payment for {p['month']}",
        f"Assalamu alaikum {p['first_name']},\n\nThe Principal has {p['what']} your payment for {p['month']}. "
        f"Log in to see it: {get_settings().app_base_url}/#/my-hours" + SIGNATURE,
    )


def _new_message(p: dict[str, Any]) -> tuple[str, str]:
    return (
        f"New message from {p['sender']}: {p['subject']}",
        f"{p['sender']} wrote:\n\n{p['body']}\n\n"
        f"Please answer in the app, not by email: {get_settings().app_base_url}/#/messages" + SIGNATURE,
    )


def _after_class(p: dict[str, Any]) -> tuple[str, str]:
    base = f"{get_settings().app_base_url}/#"
    parts = [f"Assalamu alaikum {p['first_name']},", f"Thank you for teaching today, {p['day']}."]
    if p["hours"]:
        parts.append(f"Please record your hours while you remember them: {base}/my-hours")
    if p["left"]:
        items = "\n".join(f"- {x}" for x in p["left"])
        parts.append(f"{'Also still' if p['hours'] else 'Still'} on your list:\n{items}")
        parts.append("The newsletter is due by the end of Monday. Families get it on Tuesday morning.")
    subject = "Record your hours for today" if p["hours"] else "After class: what's left"
    return subject, "\n\n".join(parts) + SIGNATURE


def _miss_you(p: dict[str, Any]) -> tuple[str, str]:
    stars = "\n".join(f"- {s['child']}: {s['stars']} {'star' if s['stars'] == 1 else 'stars'}" for s in p["stars"])
    if p["visited"]:
        hello = "It has been a while since we saw you on the school portal, and we miss you!"
        earned = "Look what was earned since your last visit:"
    else:
        hello = "We haven't seen you on the school portal yet, and we would love to have you with us!"
        earned = "Look what was earned in class:"
    parts = [f"Assalamu alaikum {p['first_name']},", hello]
    if stars:
        parts.append(f"{earned}\n{stars}")
    parts.append(
        "You can also see attendance, homework, the weekly newsletter and messages from the teachers. "
        f"A quick look means a lot to the children: {get_settings().app_base_url}/#/home"
    )
    parts.append("If you need any help with your account, please talk to us on Sunday. We're happy to help.")
    return "We miss you at Al Hidayah Academy" if p["visited"] else "Come and see your child's progress", "\n\n".join(
        parts
    ) + SIGNATURE


def _newsletter_reminder(p: dict[str, Any]) -> tuple[str, str]:
    classes = "\n".join(f"- {name}" for name in p["classes"])
    return (
        f"Newsletter due today: Sunday, {p['sunday']}",
        f"Assalamu alaikum {p['first_name']},\n\n"
        f"Families are waiting to hear what your class covered on Sunday, {p['sunday']}. "
        f"It goes to them tomorrow morning, and we don't have it yet for:\n{classes}\n\n"
        f"It only takes a minute: {get_settings().app_base_url}/#/newsletter" + SIGNATURE,
    )


TEMPLATES: dict[str, Callable[[dict[str, Any]], tuple[str, str]]] = {
    "signup_code": _signup_code,
    "reset_code": _reset_code,
    "account_exists": _account_exists,
    "account_invite": _account_invite,
    "email_change": _email_change,
    "email_changed": _email_changed,
    "enrollment_approved": _enrollment_approved,
    "enrollment_rejected": _enrollment_rejected,
    "waitlist_promoted": _waitlist_promoted,
    "enrollment_removed": _enrollment_removed,
    "class_cancelled": _class_cancelled,
    "class_changed": _class_changed,
    "payment_reminder": _payment_reminder,
    "login_code": _login_code,
    "absence_alert": _absence_alert,
    "weekly_newsletter": _weekly_newsletter,
    "staff_newsletter": _staff_newsletter,
    "announcement": _announcement,
    "removal_decided": _removal_decided,
    "payment_not_found": _payment_not_found,
    "event_cancelled": _event_cancelled,
    "event_reminder": _event_reminder,
    "pay_entered": _pay_entered,
    "new_message": _new_message,
    "newsletter_reminder": _newsletter_reminder,
    "after_class": _after_class,
    "miss_you": _miss_you,
}


def render(template: str, params: dict[str, Any]) -> tuple[str, str]:
    return TEMPLATES[template](params)


def render_email(template: str, params: dict[str, Any]) -> tuple[str, str, str]:
    """Subject, plain text and HTML."""
    subject, body = render(template, params)
    return subject, body, render_html(template, params, subject, body.removesuffix(SIGNATURE))
