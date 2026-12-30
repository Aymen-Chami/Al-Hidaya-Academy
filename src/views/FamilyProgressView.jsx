// A child's profile, for their parent: classes, latest attendance, stars, skills and comments.
import { TrendingUp, Users } from "lucide-react";
import { familyApi } from "../api/endpoints";
import StudentReport from "../components/StudentReport";
import { AttendancePill, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { cx } from "../lib/cx";
import { useResource } from "../lib/hooks";
import { formatDay, fullName, periodLabel } from "../lib/domain";

export default function FamilyProgressView({ notify, navigate, params }) {
  const overview = useResource(familyApi.overview, { interval: 0 });
  const attendance = useResource(familyApi.attendance, { interval: 0 });
  if (overview.loading) return <LoadingState label="Loading your children…" />;
  if (!overview.data) return <ErrorState error={overview.error} onRetry={overview.reload} />;
  const { students } = overview.data;
  const child = students.find((s) => s.id === Number(params.get("child"))) ?? students[0];
  if (!child) {
    return (
      <div className="page">
        <PageHeader eyebrow="Family" icon={TrendingUp} title="Child profile" />
        <EmptyState icon={Users} title="No children yet">
          Add your child on the My children page first.
        </EmptyState>
      </div>
    );
  }
  const classes = child.enrollments.filter((e) => e.status === "approved");
  const latest = attendance.data?.find((a) => a.student_id === child.id)?.records.slice(0, 6) ?? [];
  return (
    <div className="page">
      <header className="profile">
        <span className="profile__avatar" aria-hidden="true">
          {child.first_name[0]}
          {child.last_name[0]}
        </span>
        <div className="profile__main">
          <h1 className="profile__name">{fullName(child)}</h1>
          <p className="profile__classes">
            {classes.length === 0 ? "No approved classes yet" : classes.map((e) => <span key={e.id}>{`${e.class_name}, ${periodLabel(e.period)}`}</span>)}
          </p>
        </div>
        {students.length > 1 && (
          <nav className="profile__switch" aria-label="Choose a child">
            {students.map((s) => (
              <button key={s.id} type="button" className={cx(s === child && "is-current")} aria-current={s === child ? "true" : undefined} onClick={() => navigate(`my-progress?child=${s.id}`)}>
                {s.first_name}
              </button>
            ))}
          </nav>
        )}
      </header>
      {latest.length > 0 && (
        <section className="panel section-gap" aria-labelledby="latest-title">
          <h2 id="latest-title" className="panel__title">
            Latest attendance
          </h2>
          <ul className="marks">
            {latest.map((r) => (
              <li key={`${r.day}-${r.period}`}>
                <span className="muted">{formatDay(r.day, { month: "short", day: "numeric" })}</span>
                <AttendancePill status={r.status} />
                <span className="table__sub">{r.class_name}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <StudentReport key={child.id} studentId={child.id} notify={notify} title="Progress report" />
    </div>
  );
}
