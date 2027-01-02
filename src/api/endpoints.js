// One function per backend endpoint (FastAPI, /api/v1). Grouped by audience.
import { downloadFile, request, uploadFile } from "./client";

const post = (path, body) => request(path, { method: "POST", body: body ?? {} });
const patch = (path, body) => request(path, { method: "PATCH", body });
const put = (path, body) => request(path, { method: "PUT", body });
const del = (path) => request(path, { method: "DELETE" });

export const authApi = {
  me: () => request("/auth/me"),
  login: (email, password, code = null) => post("/auth/login", { email, password, code }),
  logout: () => post("/auth/logout"),
  signupRequestCode: (email) => post("/auth/signup/request-code", { email }),
  signupVerifyCode: (email, code) => post("/auth/signup/verify-code", { email, code }),
  signupComplete: (fields) => post("/auth/signup/complete", fields),
  resetRequestCode: (email) => post("/auth/password-reset/request-code", { email }),
  resetVerifyCode: (email, code) => post("/auth/password-reset/verify-code", { email, code }),
  resetComplete: (completion_token, new_password) => post("/auth/password-reset/complete", { completion_token, new_password }),
  confirmEmail: (token) => post("/auth/confirm-email", { token }),
  changePassword: (current_password, new_password) => post("/auth/me/password", { current_password, new_password }),
};

// Public: published classes with seat counts — never children's names.
export const catalogApi = {
  classes: () => request("/classes"),
};

// Any signed-in account can manage its own children and sign them up.
export const familyApi = {
  students: () => request("/me/students"),
  addStudent: (first_name, last_name) => post("/me/students", { first_name, last_name }),
  updateStudent: (id, fields) => patch(`/me/students/${id}`, fields),
  // -> { removed }: false means the child has school records and the Principal was asked instead
  removeStudent: (id) => del(`/me/students/${id}`),
  cancelRemoval: (id) => del(`/me/students/${id}/removal-request`),
  overview: () => request("/me/overview"),
  attendance: () => request("/me/attendance"),
  enroll: (student_id, class_id) => post("/enrollments", { student_id, class_id }),
  drop: (enrollmentId) => del(`/enrollments/${enrollmentId}`),
  joinWaitlist: (student_id, class_id) => post("/waitlist", { student_id, class_id }),
  setPriority: (entryId, priority) => patch(`/waitlist/${entryId}`, { priority }),
  leaveWaitlist: (entryId) => del(`/waitlist/${entryId}`),
};

export const teacherApi = {
  classes: () => request("/teacher/classes"),
  claim: (classId) => post(`/teacher/classes/${classId}/claim`),
  dropClaim: (classId) => del(`/teacher/classes/${classId}/claim`),
};

// Teachers get the classes they teach; Management and the Principal get every class.
export const attendanceApi = {
  // Everyone in the classes this person can open: { student_id, first_name, last_name, class_ids }.
  students: () => request("/attendance/students"),
  classes: (day) => request("/attendance/classes", { query: { day } }),
  sheet: (classId) => request(`/attendance/classes/${classId}`),
  // marks: [{ student_id, status }], status null = clear the mark. day: "YYYY-MM-DD".
  save: (classId, day, marks) => put(`/attendance/classes/${classId}/days/${day}`, { marks }),
  // query: { start, end, quarter?, class_id? }
  report: (query) => downloadFile("/attendance/report.pdf", query, "attendance.pdf"),
};

// Principal only: start a new school year.
export const yearApi = {
  archives: () => request("/admin/archives"),
  reset: () => post("/admin/year-reset", { confirm: true }),
  currentPdfUrl: "/api/v1/admin/enrollment.pdf",
  currentExcelUrl: "/api/v1/admin/students.xlsx",
  blankExcelUrl: "/api/v1/admin/students.xlsx?blank=true",
  archivePdfUrl: (id) => `/api/v1/admin/archives/${id}/pdf`,
  archiveExcelUrl: (id) => `/api/v1/admin/archives/${id}/xlsx`,
};

// Management + Principal (some writes are Principal-only; the server enforces it).
export const adminApi = {
  classes: () => request("/admin/classes"),
  createClass: (fields) => post("/admin/classes", fields),
  updateClass: (id, fields) => patch(`/admin/classes/${id}`, fields),
  deleteClass: (id) => del(`/admin/classes/${id}`),
  moveClass: (id, direction) => post(`/admin/classes/${id}/move`, { direction }),
  assignTeacher: (id, teacher_id) => put(`/admin/classes/${id}/teacher`, { teacher_id }),
  unassignTeacher: (id) => del(`/admin/classes/${id}/teacher`),
  enroll: (classId, student_id) => post(`/admin/classes/${classId}/enrollments`, { student_id }),
  removeEnrollment: (enrollmentId) => del(`/admin/enrollments/${enrollmentId}`),
  moveStudent: (enrollmentId, class_id) => post(`/admin/enrollments/${enrollmentId}/move`, { class_id }),
  removeWaitlist: (entryId) => del(`/admin/waitlist/${entryId}`),

  students: (q) => request("/admin/students", { query: { q } }),
  createStudent: (first_name, last_name, family_id = null) => post("/admin/students", { first_name, last_name, family_id }),

  users: (query) => request("/admin/users", { query }),
  createUser: (fields) => post("/admin/users", fields),
  updateUser: (id, fields) => patch(`/admin/users/${id}`, fields),
  // The new address gets a link to confirm. Sending the current one cancels a change that is waiting.
  changeEmail: (id, email) => put(`/admin/users/${id}/email`, { email }),

  enrollments: (query) => request("/admin/enrollments", { query }),
  approve: (id) => post(`/admin/enrollments/${id}/approve`),
  reject: (id, reason) => post(`/admin/enrollments/${id}/reject`, { reason: reason || null }),
  approveBulk: (ids) => post("/admin/enrollments/approve-bulk", { ids }),
};

// Badge counts for the menu: { messages, payments, newsletters }.
export const alertsApi = { mine: () => request("/me/alerts"), visit: () => post("/me/visit") };

// Families see their own charges and receipts; everything else here is Principal only. Amounts are in cents.
export const tuitionApi = {
  mine: () => request("/me/payments"),
  // A parent says they sent money: { amount_cents, method, sent_on, note }
  sayPaid: (chargeId, fields) => put(`/me/payments/${chargeId}/notice`, fields),
  withdrawPaid: (chargeId) => del(`/me/payments/${chargeId}/notice`),
  confirmNotice: (noticeId) => post(`/tuition/notices/${noticeId}/confirm`),
  rejectNotice: (noticeId) => post(`/tuition/notices/${noticeId}/reject`),
  // query: { payment_id } or { year }
  receipt: (query) => downloadFile("/me/receipts.pdf", query, "receipt.pdf"),
  saveReceiptAddress: (address) => put("/me/receipt-address", { address }),
  settings: () => request("/tuition/settings"),
  saveSettings: (fields) => put("/tuition/settings", fields),
  // What saving these would do to the bills, without saving.
  previewSettings: (fields) => post("/tuition/settings/preview", fields),
  families: () => request("/tuition/families"),
  setPlan: (studentId, plan) => put(`/tuition/students/${studentId}/plan`, { plan }),
  // by: "month" | "quarter"; day: any day in it
  report: (by, day) => request("/tuition/report", { query: { by, day } }),
  reportPdf: (by, day) => downloadFile("/tuition/report.pdf", { by, day }, "tuition.pdf"),
  setAmount: (chargeId, amount_cents) => patch(`/tuition/charges/${chargeId}`, { amount_cents }),
  pay: (chargeId, fields) => post(`/tuition/charges/${chargeId}/payments`, fields),
  removePayment: (paymentId) => del(`/tuition/payments/${paymentId}`),
  // Excel: the list to fill in, and reading it back. Without `save`, nothing is changed.
  paymentList: (day) => downloadFile("/tuition/payments.xlsx", { day }, "payments.xlsx"),
  importPayments: (file, day, save) => uploadFile("/tuition/import", file, { day, save }),
};

export const progressApi = {
  classSheet: (classId) => request(`/progress/classes/${classId}`),
  addSkill: (classId, name) => post(`/progress/classes/${classId}/skills`, { name }),
  removeSkill: (skillId) => del(`/progress/skills/${skillId}`),
  setLevel: (skillId, student_id, level, note) => post(`/progress/skills/${skillId}/levels`, { student_id, level, note: note || null }),
  comment: (classId, studentId, body) => post(`/progress/classes/${classId}/students/${studentId}/comments`, { body }),
  // The same stars to several students. Returns an id per student, to take them back.
  giveClassStars: (classId, studentIds, stars, reason) => post(`/progress/classes/${classId}/stars`, { student_ids: studentIds, stars, reason }),
  redeem: (classId, studentId, points, prize) => post(`/progress/classes/${classId}/students/${studentId}/redemptions`, { points, prize }),
  undo: (kind, id) => del(`/progress/entries/${kind}/${id}`),
  report: (studentId, start, end) => request(`/students/${studentId}/report`, { query: { start, end } }),
  reportPdf: (studentId, start, end) => downloadFile(`/students/${studentId}/report.pdf`, { start, end }, "student-report.pdf"),
  // Everyone in a class, one after the other.
  classReportsPdf: (classId, start, end) => downloadFile(`/progress/classes/${classId}/reports.pdf`, { start, end }, "report-cards.pdf"),
};

export const messagesApi = {
  threads: () => request("/messages"),
  recipients: () => request("/messages/recipients"),
  open: (id) => request(`/messages/${id}`),
  start: (fields) => post("/messages", fields),
  reply: (id, body) => post(`/messages/${id}/replies`, { body }),
  settle: (id) => post(`/messages/${id}/settle`), // no answer needed
  oversight: () => request("/messages/oversight"),
};

export const newsletterApi = {
  mine: () => request("/me/newsletters"),
  classes: (sunday) => request("/newsletters", { query: { sunday } }),
  save: (classId, sunday, fields) => put(`/newsletters/${classId}/${sunday}`, fields),
  copy: () => request("/me/newsletter-copy"), // teachers and the Principal: every class's, by email
  setCopy: (on) => put("/me/newsletter-copy", { on }),
};

export const assistantApi = {
  ask: (question) => post("/assistant/ask", { question }),
  manage: () => request("/assistant/answers"),
  addAnswer: (fields) => post("/assistant/answers", fields),
  updateAnswer: (id, fields) => put(`/assistant/answers/${id}`, fields),
  removeAnswer: (id) => del(`/assistant/answers/${id}`),
  removeQuestion: (id) => del(`/assistant/questions/${id}`),
  removeOldQuestions: (days) => del(`/assistant/questions?older_than_days=${days}`), // 0 = all
};

export const safetyApi = {
  student: (id) => request(`/safety/students/${id}`),
  save: (id, fields) => put(`/safety/students/${id}`, fields),
  classList: (classId) => request(`/safety/classes/${classId}`),
};

export const announcementsApi = {
  list: () => request("/announcements"),
  audiences: () => request("/announcements/audiences"),
  // { title, body } plus either audience (staff only) or class_id
  post: (fields) => post("/announcements", fields),
  // Emails it to the person writing it only.
  test: (fields) => post("/announcements/test", fields),
  edit: (id, fields) => put(`/announcements/${id}`, fields),
  remove: (id) => del(`/announcements/${id}`),
};

// Children waiting for a decision, and children without a parent account.
export const childrenAdminApi = {
  removals: () => request("/admin/removals"),
  decideRemoval: (studentId, approve) => post(`/admin/removals/${studentId}`, { approve }),
  unlinked: () => request("/admin/unlinked-students"),
  link: (studentId, family_id) => post(`/admin/students/${studentId}/link`, { family_id }),
};

export const importApi = {
  preview: (file) => uploadFile("/admin/import/preview", file),
  run: (tables) => post("/admin/import", { tables }),
  runStudents: (groups) => post("/admin/import/students", { groups }),
};

// What visitors see on the front page. Anyone can read it; the Principal saves it.
export const schoolInfoApi = {
  get: () => request("/school-info"),
  save: (fields) => put("/school-info", fields),
};

// Totals for the charts on the staff Home page.
export const insightsApi = {
  get: () => request("/admin/insights"),
  followedUp: (studentId, note) => put(`/admin/follow-ups/${studentId}`, { note }),
  reopen: (studentId) => del(`/admin/follow-ups/${studentId}`),
};

// The week at home for parents, and the value of the week.
export const guideApi = { get: () => request("/guide") };

export const weekApi = {
  mine: () => request("/me/week"),
  homeStar: (studentId, value, given) => put(`/me/home-stars/${studentId}/${value}`, { given }),
  thank: (teacherId) => put(`/me/thanks/${teacherId}`, {}),
  thanks: () => request("/me/thanks"), // teachers: who thanked them
  values: () => request("/value-weeks"), // this week and the next ones
  setValue: (sunday, fields) => put(`/value-weeks/${sunday}`, fields),
};

export const checklistApi = {
  mine: () => request("/me/checklist"),
  rating: () => request("/me/rating"), // their own only
  tick: (id, day, done) => put(`/me/checklist/${id}`, { day, done }),
  items: () => request("/admin/checklist-items"), // the Principal's own lines
  addItem: (name) => post("/admin/checklist-items", { name }),
  removeItem: (id) => del(`/admin/checklist-items/${id}`),
};

export const absencesApi = {
  mine: () => request("/me/absences"),
  report: (fields) => post("/me/absences", fields),
  cancel: (id) => del(`/me/absences/${id}`),
  coming: () => request("/absences"), // teachers: their classes; staff: all
};

export const calendarApi = {
  get: () => request("/calendar"),
  download: () => downloadFile("/calendar.ics", undefined, "al-hidayah-calendar.ics"),
  feedPath: "/api/v1/calendar.ics",
  saveDates: (fields) => put("/calendar/dates", fields),
  add: (fields) => post("/calendar/events", fields),
  edit: (id, fields) => put(`/calendar/events/${id}`, fields),
  remove: (id) => del(`/calendar/events/${id}`),
};

export const homeworkApi = {
  mine: () => request("/me/homework"),
  tick: (newsletterId, studentId, done) => put(`/me/homework/${newsletterId}/${studentId}`, { done }),
};

// Event sign-up sheets. items: [{ id?, kind: "bring" | "help", name, spots }]
export const eventsApi = {
  list: () => request("/events"),
  add: (fields) => post("/events", fields), // plus announce: true to email families
  edit: (id, fields) => put(`/events/${id}`, fields),
  remove: (id) => del(`/events/${id}`),
  signUp: (itemId, note) => put(`/events/items/${itemId}/me`, { note }),
  stepBack: (itemId) => del(`/events/items/${itemId}/me`),
};

// Hours and pay: a teacher's own, or every teacher's for the Principal. Nobody else.
export const timesheetApi = {
  mine: () => request("/me/timesheet"),
  add: (fields) => post("/me/timesheet", fields),
  edit: (id, fields) => put(`/me/timesheet/${id}`, fields),
  remove: (id) => del(`/me/timesheet/${id}`),
  month: (month) => request("/timesheets", { query: { month } }),
  setAccess: (teacherId, enabled) => put(`/timesheets/${teacherId}/access`, { enabled }),
  setPay: (teacherId, month, fields) => put(`/timesheets/${teacherId}/${month}`, fields),
  removePay: (teacherId, month) => del(`/timesheets/${teacherId}/${month}`),
};

export const reportsApi = {
  get: () => request("/admin/reports"),
  // Report cards, learning, attendance by class, tuition ahead (the Principal), and families.
  analytics: () => request("/admin/analytics"),
  reportCards: (quarter) => request("/admin/report-cards", { query: { quarter } }),
  pdf: () => downloadFile("/admin/reports.pdf", undefined, "school-report.pdf"),
  portalUse: () => request("/admin/portal-use"), // the Principal
  savePortalUse: (missYouDays) => put("/admin/portal-use", { miss_you_days: missYouDays }),
  followUp: () => request("/admin/follow-up-settings"),
  saveFollowUp: (fields) => put("/admin/follow-up-settings", fields),
};
