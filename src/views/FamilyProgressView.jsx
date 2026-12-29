// A parent's view of how each child is doing.
import { useState } from "react";
import { TrendingUp, Users } from "lucide-react";
import { familyApi } from "../api/endpoints";
import StudentReport from "../components/StudentReport";
import { EmptyState, ErrorState, LoadingState, PageHeader, Segmented } from "../components/ui";
import { useResource } from "../lib/hooks";

export default function FamilyProgressView({ notify }) {
  const students = useResource(familyApi.students, { interval: 0 });
  const [picked, setPicked] = useState(null);
  if (students.loading) return <LoadingState label="Loading your children…" />;
  if (!students.data) return <ErrorState error={students.error} onRetry={students.reload} />;
  const current = picked ?? students.data[0]?.id;
  return (
    <div className="page">
      <PageHeader eyebrow="Family" icon={TrendingUp} title="Progress" description="Attendance, stars, progress and comments from your child's teachers." />
      {students.data.length === 0 ? (
        <EmptyState icon={Users} title="No children yet">
          Add your child on the My children page first.
        </EmptyState>
      ) : (
        <>
          {students.data.length > 1 && (
            <div className="page-tabs">
              <Segmented label="Child" value={current} onChange={setPicked} options={students.data.map((s) => ({ value: s.id, label: s.first_name }))} />
            </div>
          )}
          <StudentReport key={current} studentId={current} notify={notify} />
        </>
      )}
    </div>
  );
}
