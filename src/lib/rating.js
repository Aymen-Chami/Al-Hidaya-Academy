// The parts of a teacher's rating: [done, due] of each, and what it counts.
export const RATING_PARTS = [
  { key: "attendance", label: "Attendance", means: "every student marked on the day of class", of: (t) => [t.attendance_done, t.attendance_due] },
  { key: "stars", label: "Stars", means: "students given stars for our values", of: (t) => [t.starred, t.students] },
  { key: "progress", label: "Progress", means: "students with a new level or comment", of: (t) => [t.updated, t.students] },
  { key: "newsletter", label: "Newsletter", means: "written by the teacher before Tuesday at 9 am, when families get it", of: (t) => [t.newsletters_done, t.newsletters_due] },
  { key: "answers", label: "Answers", means: "parents' messages answered within 2 days", of: (t) => [t.answers_done, t.answers_due] },
  { key: "extras", label: "Extras", means: "hours recorded, and anything the Principal added to the checklist", of: (t) => [t.checklist_done, t.checklist_due] },
];
