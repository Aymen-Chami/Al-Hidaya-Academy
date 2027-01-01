"""How the school's emails look: the logo on navy with a gold line, the message, and a button into the app.

Built from the same text as the plain version, so the two always say the same. Tables and inline styles are
what email programs understand; the logo travels with the email, so it shows without loading anything."""

import re
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.services.notify.rich_text import to_html

LOGO_CID = "logo@alhidayah"
FONT = "'Segoe UI',Roboto,Helvetica,Arial,sans-serif"

# Where the button goes, per template. Emails with a code have no button: the code is typed where it was asked for.
_BUTTONS = {
    "account_exists": ("Log in", "login"),
    "account_invite": ("Set up your account", "signup"),
    "email_changed": ("Log in", "login"),
    "class_cancelled": ("Choose another class", "signup-sheet"),
    "payment_reminder": ("See your payments", "my-payments"),
    "payment_not_found": ("Send a message", "messages"),
    "absence_alert": ("Report an absence", "absences"),
    "weekly_newsletter": ("Open the newsletter", "my-newsletter"),
    "staff_newsletter": ("Open the newsletters", "newsletter"),
    "announcement": ("Open the app", "announcements"),
    "event_reminder": ("See the sign-up list", "events"),
    "event_cancelled": ("Open the app", "events"),
    "pay_entered": ("See your hours", "my-hours"),
    "new_message": ("Answer in the app", "messages"),
    "newsletter_reminder": ("Write the newsletter", "newsletter"),
    "after_class": ("Open my checklist", "home"),
    "miss_you": ("See what's new", "home"),
}
_CODES = {"signup_code": "Your verification code", "login_code": "Your login code", "reset_code": "Reset your password"}


@lru_cache
def logo() -> bytes:
    return (Path(__file__).parents[2] / "assets" / "email-logo.png").read_bytes()


def _button(template: str, p: dict[str, Any]) -> str:
    if template in _CODES:
        return ""
    label, path = _BUTTONS.get(template, ("Open the app", "home"))
    if template == "email_change":
        label, path = "Confirm my new email", f"confirm-email?token={p.get('code', '')}"
    url = escape(f"{get_settings().app_base_url}/#/{path}")
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 4px"><tr>'
        '<td bgcolor="#465a9c" style="border-radius:24px;background:#465a9c">'
        f'<a href="{url}" style="display:inline-block;padding:12px 26px;font:bold 15px {FONT};color:#ffffff;'
        f'text-decoration:none">{escape(label)}</a></td></tr></table>'
    )


def _newsletter(template: str, p: dict[str, Any]) -> str:
    family = template == "weekly_newsletter"
    who_for = "your children" if family else "every class"
    parts = [to_html(f"Assalamu alaikum {p['first_name']},\n\nHere's what {who_for} covered this week.")]
    for c in p["classes"]:
        who = " \u00b7 ".join(x for x in (c["teacher"], c["children"] and "for " + ", ".join(c["children"])) if x)
        practice = ""
        if c["homework"]:
            practice = '<p style="margin:12px 0 4px;font-weight:bold">To practice</p>' + to_html(c["homework"])
        parts.append(
            '<div style="margin:0 0 18px;padding:16px 18px 2px;border-left:4px solid #d9ae3c;background:#f7f7fb">'
            f'<p style="margin:0;font-size:17px;font-weight:bold;color:#1a2445">{escape(c["name"])}</p>'
            f'<p style="margin:0 0 10px;font-size:14px;color:#55556a">{escape(c["period"])} \u00b7 {escape(who)}</p>'
            f"{to_html(c['covered'])}{practice}</div>"
        )
    if p.get("value"):  # emails queued by an older version don't have it
        idea = " On your Home page there's a question to ask your child and something small to try together."
        parts.append(to_html(f"Our value this week: {p['value']}.{idea if family else ''}"))
    if not family:
        parts.append(to_html("Don't want this email? You can turn it off on the Newsletter page."))
    return "".join(parts)


def render_html(template: str, p: dict[str, Any], subject: str, text: str) -> str:
    """`text` is the plain version without its signature."""
    title = p["title"] if template == "announcement" else _CODES.get(template, subject)
    if template in ("weekly_newsletter", "staff_newsletter"):
        content = _newsletter(template, p)
    elif template == "announcement":
        content = to_html(p["body"], formatted=True)
        if "class_name" in p:
            note = f"Sent by {p['sender']} to the families of {p['class_name']}. To answer, send a message in the app."
            content += f'<p style="margin:0 0 16px;font-size:14px;color:#55556a">{escape(note)}</p>'
    else:
        content = to_html(text)
    if template in _CODES:
        content = (
            '<p style="margin:0 0 18px;padding:16px;border-radius:12px;background:#e6eaf6;text-align:center;'
            f'font-size:30px;font-weight:bold;letter-spacing:8px;color:#1a2445">{escape(p["code"])}</p>'
        ) + content
    first = escape(re.sub(r"\s+", " ", text)[:120])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f4f4f7">
<div style="display:none;max-height:0;overflow:hidden">{first}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#f4f4f7"><tr>
<td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">
<tr><td align="center" bgcolor="#1a2445" style="padding:18px;background:#1a2445;border-bottom:4px solid #d9ae3c">
<img src="cid:{LOGO_CID}" width="190" alt="Al Hidayah Academy" style="display:block;border:0;width:190px;\
height:auto;color:#ffffff;font:bold 20px {FONT}"></td></tr>
<tr><td bgcolor="#ffffff" style="padding:28px 26px;background:#ffffff;font:16px/1.6 {FONT};color:#111118;\
word-break:break-word">
<h1 dir="auto" style="margin:0 0 16px;font-size:23px;line-height:1.3;color:#1a2445">{escape(title)}</h1>
{content}
{_button(template, p)}
</td></tr>
<tr><td align="center" style="padding:18px;font:13px/1.5 {FONT};color:#55556a">
Al Hidayah Academy Sunday School</td></tr>
</table></td></tr></table></body></html>"""
