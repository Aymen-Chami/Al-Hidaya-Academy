# Security review guide

For a developer who did not write this code. The app holds children's names, attendance, allergies,
emergency contacts and tuition records. The automated tests are not a substitute for this review.
No independent review has been done yet.

## Set up

Follow README.md, then `python -m app.cli seed`. Run `RUN_SLOW=1 uv run pytest` in `backend/`.

## Check these first

| Question | Where to look |
|---|---|
| Can a parent reach another family's child, report, charges or messages by changing an id? | `app/api/routes/family.py`, `communication.py`, `progress.py`, `tuition.py`, `school.py`, `tests/test_rbac.py` |
| Can a teacher see safety information or records for a class they don't teach, or after a child leaves? | `services/queries/school.py`, `services/queries/progress.py` |
| Can a parent report an absence, tick homework, see a receipt or mark a payment for another family? | `app/api/routes/community.py`, `tuition.py`, `tests/test_community.py` |
| Can "I sent a payment" ever count as paid without the Principal? | `services/engine/tuition.py` (`notify_paid`, `confirm_notice`) |
| Can anyone but the Principal and that teacher see hours or pay (also through alerts, emails or the audit log)? | `app/api/routes/timesheets.py`, `services/queries/timesheets.py`, `tests/test_community.py` |
| Can the login code be skipped, guessed or reused? | `services/auth/flows.py` |
| Do sessions end on logout, password change and deactivation? | `services/auth/` |
| Can linking a child to a parent expose the wrong child? | `services/engine/people.py` (`link_to_family`) |
| Can an uploaded workbook crash or exhaust the server? | `services/attendance_xlsx.py`, `nginx/nginx.conf` |
| Does the AI get anything besides the school's approved answers and the question? | search `OPENAI_API_KEY` in `backend/app` |
| Do logs, emails or errors reveal private details? | `services/notify/templates.py`, API logs |
| Are the yearly reset and permanent removals safe against mistakes? | `services/engine/` |

## On the live server

- `.env` is readable only by the owner, with a random `SECRET_KEY`. HTTPS only; the database isn't public.
- Backups are copied to a private place, and a restore has been practised.
- Every staff account belongs to a current staff member.
- Packages are current: `npm audit` and a Python dependency audit.

## Report

For each finding, note how to reproduce it, who is affected and how serious it is. Use demo data only.
