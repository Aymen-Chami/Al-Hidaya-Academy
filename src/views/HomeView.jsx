// The first page after logging in: what needs attention, for each role. Everything here links to
// the page where it's dealt with.
import { useCallback, useState } from "react";
import { BookOpen, CalendarCheck, CalendarX, ChevronRight, CircleCheck, ClipboardCheck, Clock, CreditCard, HeartPulse, House, Megaphone, MessageCircle, Newspaper, Star, UserPlus, Users } from "lucide-react";
import { absencesApi, announcementsApi, attendanceApi, calendarApi, childrenAdminApi, eventsApi, familyApi, homeworkApi, messagesApi, progressApi, safetyApi, tuitionApi } from "../api/endpoints";
import { isAdmin, isPrincipal, isTeacher, useAuth } from "../auth/context";
import Insights from "../components/Insights";
import { AttendancePill, EmptyState, ErrorState, LoadingState, PageHeader, Pill } from "../components/ui";
import { cx } from "../lib/cx";
import { useAction, useResource } from "../lib/hooks";
import { CHARGE_STATUS, formatDate, formatDay, formatDays, fullName, lastSunday, periodLabel, plural, schoolYear, toDay, usd } from "../lib/domain";

export default function HomeView({ navigate, alerts, notify }) {
  const { user } = useAuth();
  const Body = isAdmin(user) ? AdminHome : isTeacher(user) ? TeacherHome : ParentHome;
  return (
    <div className="page">
      <PageHeader eyebrow="Home" icon={House} title={`Welcome, ${user.first_name}`} description={new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" })} />
      <Body user={user} navigate={navigate} alerts={alerts} notify={notify} />
    </div>
  );
}

// ---------------------------------------------------------------- shared pieces

// tasks: [{ show, icon, text, detail?, to, urgent? }]. `ready` is false until every count is known,
// so "all caught up" never appears too early.
function Tasks({ tasks, ready, navigate }) {
  const open = tasks.filter((t) => t.show);
  return (
    <section className="panel" aria-labelledby="tasks-title">
      <h2 id="tasks-title" className="panel__title">
        Needs your attention
      </h2>
      {open.length > 0 ? (
        <ul className="tasks">
          {open.map((t) => (
            <li key={t.text}>
              <button type="button" className={cx("task", t.urgent && "task--urgent")} onClick={() => navigate(t.to)}>
                <span className="task__icon" aria-hidden="true">
                  <t.icon size={18} />
                </span>
                <span className="task__text">
                  {t.text}
                  {t.detail && <span className="table__sub">{t.detail}</span>}
                </span>
                <ChevronRight size={18} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      ) : ready ? (
        <p className="all-clear">
          <CircleCheck size={18} aria-hidden="true" />
          You're all caught up.
        </p>
      ) : (
        <p className="muted section-gap--sm">Checking…</p>
      )}
    </section>
  );
}

function LatestAnnouncement({ navigate }) {
  const list = useResource(announcementsApi.list, { interval: 60000 });
  const latest = list.data?.[0];
  return (
    <section className="panel" aria-labelledby="news-title">
      <div className="home-head">
        <h2 id="news-title" className="panel__title">
          Latest announcement
        </h2>
        {latest && (
          <button type="button" className="btn btn--link" onClick={() => navigate("announcements")}>
            See all
          </button>
        )}
      </div>
      {latest ? (
        <>
          <p className="rows__title section-gap--sm">{latest.title}</p>
          <p className="prewrap clamp">{latest.body}</p>
          <p className="muted">{[latest.class_name, formatDate(latest.created_at)].filter(Boolean).join(" · ")}</p>
        </>
      ) : (
        <p className="muted section-gap--sm">{list.loading ? "Loading…" : list.error ? "Couldn't load announcements." : "Nothing yet."}</p>
      )}
    </section>
  );
}

const behindText = (n) => (n === 1 ? "1 family is behind on tuition" : `${n} families are behind on tuition`);

const unreadTask = (alerts) => ({ show: alerts.messages > 0, icon: MessageCircle, text: plural(alerts.messages, "conversation") + " with new messages", to: "messages" });

function useClassesOn(day) {
  return useResource(
    useCallback(() => attendanceApi.classes(day), [day]),
    { interval: 30000 }
  );
}
const dayName = (day) => (day === toDay(new Date()) ? "today" : formatDay(day, { weekday: "long", month: "long", day: "numeric" }));

// Absences parents reported for the coming days. Nothing is shown when there are none.
function ComingAbsences() {
  const list = useResource(absencesApi.coming, { interval: 60000 });
  if (!list.data?.length) return null;
  return (
    <section className="panel" aria-labelledby="absences-title">
      <h2 id="absences-title" className="panel__title">
        Reported absences
      </h2>
      <p className="muted">On the day, these are marked Other for you.</p>
      <ul className="rows">
        {list.data.map((a) => (
          <li key={a.id} className="rows__item">
            <div className="rows__main">
              <p className="rows__title">
                {fullName(a)}: {a.note}
              </p>
              <p className="muted">{a.classes}</p>
            </div>
            <span className="muted">{formatDay(a.day, { month: "short", day: "numeric" })}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function NextDates({ navigate }) {
  const cal = useResource(calendarApi.get, { interval: 300000 });
  const today = toDay(new Date());
  const next = cal.data?.class_days.find((d) => d >= today);
  const events = (cal.data?.events ?? []).filter((e) => e.last_day >= today).slice(0, 3);
  if (!next && events.length === 0) return null;
  return (
    <section className="panel" aria-labelledby="dates-title">
      <div className="home-head">
        <h2 id="dates-title" className="panel__title">
          Coming up
        </h2>
        <button type="button" className="btn btn--link" onClick={() => navigate("calendar")}>
          See calendar
        </button>
      </div>
      <ul className="rows">
        {next && (
          <li className="rows__item">
            <span className="rows__main rows__title">Next class</span>
            <span className="muted">{dayName(next)}</span>
          </li>
        )}
        {events.map((e) => (
          <li key={e.id} className="rows__item">
            <span className="rows__main rows__title">{e.title}</span>
            <span className="muted">{formatDays(e)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- Management and Principal

function AdminHome({ user, navigate, alerts }) {
  const principal = isPrincipal(user);
  const day = lastSunday();
  const classes = useClassesOn(day);
  const oversight = useResource(messagesApi.oversight, { interval: 60000, enabled: principal });
  const unlinked = useResource(childrenAdminApi.unlinked, { interval: 60000 });
  const waiting = oversight.data?.teachers.reduce((n, t) => n + t.waiting, 0) ?? 0;
  const tasks = [
    { show: alerts.pending > 0, icon: ClipboardCheck, text: `${plural(alerts.pending, "class request")} waiting for ${principal ? "your decision" : "the Principal"}`, to: "approvals" },
    { show: alerts.removals > 0, icon: Users, text: `${plural(alerts.removals ?? 0, "request")} to remove a child`, to: "approvals" },
    { show: alerts.overdue > 0, icon: CreditCard, text: behindText(alerts.overdue), to: "payments", urgent: true },
    { show: alerts.payment_notices > 0, icon: CreditCard, text: `${plural(alerts.payment_notices ?? 0, "payment")} to confirm`, detail: "Parents say they sent them.", to: "payments" },
    unreadTask(alerts),
    { show: alerts.timesheets > 0, icon: Clock, text: `${plural(alerts.timesheets ?? 0, "month")} of teacher hours without a payment`, to: "teacher-hours" },
    { show: waiting > 0, icon: MessageCircle, text: `${plural(waiting, "parent message")} waiting for a teacher's answer`, to: "messages?show=teachers" },
    { show: unlinked.data?.length > 0, icon: UserPlus, text: `${plural(unlinked.data?.length ?? 0, "child", "ren")} without a parent account`, to: "people" },
  ];
  const ready = alerts.messages !== undefined && !unlinked.loading && !oversight.loading;
  return (
    <div className="home-grid">
      <Tasks tasks={tasks} ready={ready} navigate={navigate} />
      <SundayAttendance classes={classes} day={day} navigate={navigate} />
      <Insights />
      <ComingAbsences />
      <LatestAnnouncement navigate={navigate} />
      <section className="panel" aria-labelledby="shortcuts-title">
        <h2 id="shortcuts-title" className="panel__title">
          Shortcuts
        </h2>
        <div className="shortcuts">
          {[
            { icon: Megaphone, text: "New announcement", to: "announcements?new" },
            principal && { icon: CreditCard, text: "Record payment", to: "payments" },
            principal && { icon: UserPlus, text: "Add account", to: "people?add" },
            { icon: CalendarCheck, text: "Take attendance", to: "attendance" },
          ]
            .filter(Boolean)
            .map((s) => (
              <button key={s.to} type="button" className="btn btn--ghost" onClick={() => navigate(s.to)}>
                <s.icon size={18} aria-hidden="true" />
                {s.text}
              </button>
            ))}
        </div>
      </section>
    </div>
  );
}

function SundayAttendance({ classes, day, navigate }) {
  const withStudents = (classes.data ?? []).filter((c) => c.student_count > 0);
  const left = withStudents.filter((c) => c.marked_count < c.student_count);
  return (
    <section className="panel" aria-labelledby="sunday-title">
      <div className="home-head">
        <h2 id="sunday-title" className="panel__title">
          Attendance {day === toDay(new Date()) ? "today" : "last Sunday"}
        </h2>
        <button type="button" className="btn btn--link" onClick={() => navigate("attendance")}>
          See all
        </button>
      </div>
      {!classes.data ? (
        <p className="muted section-gap--sm">{classes.error ? "Couldn't load attendance." : "Loading…"}</p>
      ) : withStudents.length === 0 ? (
        <p className="muted section-gap--sm">No classes with students yet.</p>
      ) : (
        <>
          <p className="muted">
            {withStudents.length - left.length} of {plural(withStudents.length, "class", "es")} fully marked, {formatDay(day)}
          </p>
          {left.length === 0 ? (
            <p className="all-clear">
              <CircleCheck size={18} aria-hidden="true" />
              Every class is marked.
            </p>
          ) : (
            <ul className="rows">
              {left.slice(0, 5).map((c) => (
                <li key={c.id} className="rows__item">
                  <div className="rows__main">
                    <p className="rows__title">{c.name}</p>
                    <p className="muted">
                      {periodLabel(c.period)} · {c.teacher?.label ?? "No teacher"}
                    </p>
                  </div>
                  <Pill tone={c.marked_count ? "warning" : "neutral"}>{c.marked_count ? `${c.marked_count} of ${c.student_count}` : "Not marked"}</Pill>
                </li>
              ))}
            </ul>
          )}
          {left.length > 5 && <p className="muted">and {left.length - 5} more</p>}
        </>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- Teacher

function TeacherHome({ navigate, alerts }) {
  const day = lastSunday();
  const classes = useClassesOn(day);
  if (classes.loading) return <LoadingState label="Loading your classes…" />;
  if (!classes.data) return <ErrorState error={classes.error} onRetry={classes.reload} />;
  const tasks = [
    { show: alerts.newsletters > 0, icon: Newspaper, text: `${plural(alerts.newsletters ?? 0, "newsletter")} to write`, detail: "Families get it by email on Wednesday morning.", to: "newsletter" },
    unreadTask(alerts),
  ];
  return (
    <div className="home-grid">
      <section className="panel home-grid__wide" aria-labelledby="mine-title">
        <h2 id="mine-title" className="panel__title">
          My classes
        </h2>
        {classes.data.length === 0 ? (
          <EmptyState
            size="compact"
            icon={CalendarCheck}
            title="No class yet"
            action={
              <button type="button" className="btn btn--primary" onClick={() => navigate("teacher")}>
                Choose a class
              </button>
            }
          />
        ) : (
          <>
            <p className="muted">Attendance for {dayName(day)}</p>
            <ul className="rows">
              {classes.data.map((c) => {
                const done = c.student_count > 0 && c.marked_count >= c.student_count;
                return (
                  <li key={c.id} className="rows__item rows__item--wrap">
                    <div className="rows__main">
                      <p className="rows__title">{c.name}</p>
                      <p className="muted">
                        {periodLabel(c.period)} · {plural(c.student_count, "student")}
                        {c.marked_count > 0 && !done && `, ${c.marked_count} marked`}
                      </p>
                    </div>
                    {c.student_count === 0 ? (
                      <Pill>No students yet</Pill>
                    ) : (
                      <button type="button" className={cx("btn", done ? "btn--ghost" : "btn--primary")} onClick={() => navigate(`attendance?class=${c.id}`)} aria-label={`${done ? "Review" : "Take"} attendance for ${c.name}`}>
                        <CalendarCheck size={16} aria-hidden="true" />
                        {done ? "Done, review" : "Take attendance"}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>
      <Tasks tasks={tasks} ready={alerts.messages !== undefined} navigate={navigate} />
      <ComingAbsences />
      <NextDates navigate={navigate} />
      <LatestAnnouncement navigate={navigate} />
    </div>
  );
}

// ---------------------------------------------------------------- Parent

function ParentHome({ navigate, alerts, notify }) {
  const overview = useResource(familyApi.overview, { interval: 30000 });
  const attendance = useResource(familyApi.attendance, { interval: 30000 });
  const payments = useResource(tuitionApi.mine, { interval: 30000 });
  if (overview.loading) return <LoadingState label="Loading…" />;
  if (!overview.data) return <ErrorState error={overview.error} onRetry={overview.reload} />;
  const { students } = overview.data;
  if (students.length === 0) {
    return (
      <EmptyState
        icon={Users}
        title="Add your first child"
        action={
          <button type="button" className="btn btn--primary" onClick={() => navigate("children")}>
            <UserPlus size={16} aria-hidden="true" />
            Add a child
          </button>
        }
      >
        Then choose their classes on the sign-up sheet.
      </EmptyState>
    );
  }
  return (
    <div className="home-grid">
      <section className="panel home-grid__wide" aria-labelledby="kids-title">
        <div className="home-head">
          <h2 id="kids-title" className="panel__title">
            My children
          </h2>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => navigate("absences")}>
            <CalendarX size={15} aria-hidden="true" />
            Report an absence
          </button>
        </div>
        <ul className="rows">
          {students.map((s) => (
            <ChildLine key={s.id} student={s} latest={attendance.data?.find((a) => a.student_id === s.id)?.records[0]} navigate={navigate} />
          ))}
        </ul>
      </section>
      <Homework students={students} notify={notify} />
      <HelpWanted navigate={navigate} />
      <NextDates navigate={navigate} />
      <NextPayment payments={payments} navigate={navigate} />
      <section className="panel" aria-labelledby="messages-title">
        <h2 id="messages-title" className="panel__title">
          Messages
        </h2>
        <p className={cx("section-gap--sm", !alerts.messages && "muted")}>
          {alerts.messages === undefined ? "Checking…" : alerts.messages > 0 ? <strong>{plural(alerts.messages, "conversation")} with new messages</strong> : "No new messages."}
        </p>
        <button type="button" className={cx("btn btn--sm", alerts.messages > 0 ? "btn--primary" : "btn--ghost")} onClick={() => navigate("messages")}>
          <MessageCircle size={16} aria-hidden="true" />
          Open messages
        </button>
      </section>
      <LatestAnnouncement navigate={navigate} />
    </div>
  );
}

function ChildLine({ student: s, latest, navigate }) {
  const today = toDay(new Date());
  const fetchReport = useCallback(() => progressApi.report(s.id, schoolYear(today).from, today), [s.id, today]);
  const report = useResource(fetchReport, { interval: 0 });
  const fetchSafety = useCallback(() => safetyApi.student(s.id), [s.id]);
  const safety = useResource(fetchSafety, { interval: 0 });
  const pending = s.enrollments.filter((e) => e.status === "pending").length;
  const inClass = s.enrollments.some((e) => e.status !== "rejected") || s.waitlist.length > 0;
  return (
    <li className="rows__item rows__item--wrap">
      <div className="rows__main">
        <p className="rows__title">
          <button type="button" className="name-link" onClick={() => navigate(`my-progress?child=${s.id}`)}>
            {s.first_name}
            <ChevronRight size={16} aria-hidden="true" />
          </button>
        </p>
        <p className="home-line">
          {latest ? (
            <>
              <AttendancePill status={latest.status} />
              <span className="muted">{formatDay(latest.day, { month: "short", day: "numeric" })}</span>
            </>
          ) : (
            <span className="muted">No attendance yet</span>
          )}
          {report.data && (
            <span className="home-stars">
              <Star size={14} aria-hidden="true" />
              {plural(report.data.points.stars, "star")}
            </span>
          )}
          {pending > 0 && <Pill tone="warning">{plural(pending, "class", "es")} pending</Pill>}
        </p>
      </div>
      <div className="rows__tools">
        {!inClass && (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => navigate("signup-sheet")}>
            <BookOpen size={15} aria-hidden="true" />
            Choose classes
          </button>
        )}
        {!safety.loading && !safety.error && !safety.data && (
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => navigate("children")} aria-label={`Add safety information for ${s.first_name}`}>
            <HeartPulse size={15} aria-hidden="true" />
            Add safety information
          </button>
        )}
      </div>
    </li>
  );
}

// Open event sheets, with what this parent already took on.
function HelpWanted({ navigate }) {
  const sheets = useResource(eventsApi.list, { interval: 60000 });
  if (!sheets.data?.length) return null;
  return (
    <section className="panel" aria-labelledby="events-title">
      <h2 id="events-title" className="panel__title">
        Event sign-up
      </h2>
      <ul className="rows">
        {sheets.data.slice(0, 3).map((s) => {
          const mine = s.items.filter((i) => i.people.some((p) => p.mine));
          const left = s.items.reduce((n, i) => n + i.spots - i.people.length, 0);
          return (
            <li key={s.id} className="rows__item">
              <div className="rows__main">
                <p className="rows__title">{s.title}</p>
                <p className="muted">{[dayName(s.day), mine.length > 0 ? `you: ${mine.map((i) => i.name).join(", ")}` : left > 0 ? `${plural(left, "spot")} left` : "full"].join(" · ")}</p>
              </div>
              <button type="button" className={cx("btn btn--sm", mine.length === 0 && left > 0 ? "btn--primary" : "btn--ghost")} aria-label={`Open the sign-up sheet for ${s.title}`} onClick={() => navigate("events")}>
                {mine.length === 0 && left > 0 ? "Sign up" : "Open"}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// The latest homework from each child's classes, with a box to tick when it's done.
function Homework({ students, notify }) {
  const list = useResource(homeworkApi.mine, { interval: 60000 });
  const [saving, setSaving] = useState({}); // ticks shown before the server has answered
  const { run } = useAction(notify);
  const tick = (key, h, done) =>
    run(key, async () => {
      setSaving((s) => ({ ...s, [key]: done }));
      try {
        await homeworkApi.tick(h.newsletter_id, h.student_id, done);
      } finally {
        await list.reload();
        setSaving((s) => ({ ...s, [key]: undefined }));
      }
    });
  if (!list.data?.length) return null;
  return (
    <section className="panel home-grid__wide" aria-labelledby="homework-title">
      <h2 id="homework-title" className="panel__title">
        Homework
      </h2>
      <div className="homework">
        {students
          .filter((s) => list.data.some((h) => h.student_id === s.id))
          .map((s) => (
            <div key={s.id}>
              <h3 className="rows__title">{s.first_name}</h3>
              {list.data
                .filter((h) => h.student_id === s.id)
                .map((h) => {
                  const key = `${h.newsletter_id}-${s.id}`;
                  const done = saving[key] ?? h.done;
                  return (
                    <label key={key} className={cx("homework__item", done && "is-done")}>
                      <input
                        type="checkbox"
                        checked={done}
                        onChange={(e) => tick(key, h, e.target.checked)}
                      />
                      <span>
                        <span className="prewrap">{h.homework}</span>
                        <span className="table__sub">
                          {h.class_name}, {formatDay(h.sunday, { month: "short", day: "numeric" })}
                        </span>
                      </span>
                    </label>
                  );
                })}
            </div>
          ))}
      </div>
    </section>
  );
}

function NextPayment({ payments, navigate }) {
  const open = (payments.data?.charges ?? []).filter((c) => c.balance_cents > 0).sort((a, b) => a.due_date.localeCompare(b.due_date));
  const next = open[0];
  const owed = open.reduce((n, c) => n + c.balance_cents, 0);
  return (
    <section className="panel" aria-labelledby="pay-title">
      <div className="home-head">
        <h2 id="pay-title" className="panel__title">
          Next payment
        </h2>
        <button type="button" className="btn btn--link" onClick={() => navigate("my-payments")}>
          See payments
        </button>
      </div>
      {next ? (
        <>
          <p className="home-amount">
            {usd(next.balance_cents)} <Pill tone={CHARGE_STATUS[next.status].tone}>{CHARGE_STATUS[next.status].label}</Pill>
          </p>
          <p className="muted">
            {next.label}, due {formatDay(next.due_date)}
          </p>
          {open.length > 1 && <p className="muted">{usd(owed)} owed in total</p>}
        </>
      ) : (
        <p className="muted section-gap--sm">{payments.data ? "Nothing to pay right now." : payments.error ? "Couldn't load payments." : "Loading…"}</p>
      )}
    </section>
  );
}

