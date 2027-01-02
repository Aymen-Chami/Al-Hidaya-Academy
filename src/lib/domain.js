// Shared vocabulary for periods, statuses and names (mirrors the backend enums).

// Backend Period values: "1" | "2" | "3" | "year" ("All Periods" is a separate, year-long bucket).
export const PERIODS = ["1", "2", "3", "year"];

export function periodLabel(p) {
  return p === "year" ? "All Periods" : `Period ${p}`;
}

// Enrollment status → label + pill tone. Pending holds the seat until the Principal decides.
export const STATUS = {
  pending: { label: "Pending approval", short: "Pending", tone: "warning" },
  approved: { label: "Approved", short: "Approved", tone: "success" },
  rejected: { label: "Not approved", short: "Not approved", tone: "draft" },
};

export const isActive = (status) => status === "pending" || status === "approved";

export function priorityText(priority) {
  return priority === 1 ? "1st choice" : priority === 2 ? "2nd choice" : priority === 3 ? "3rd choice" : "unranked";
}

// Crown cycles unranked → 1st → 2nd → 3rd → unranked (the server clears that rank elsewhere).
export function nextPriority(priority) {
  return priority == null ? 1 : priority === 1 ? 2 : priority === 2 ? 3 : null;
}

export function plural(n, word, suffix = "s") {
  return `${n} ${word}${n === 1 ? "" : suffix}`;
}

export const fullName = (p) => (p ? `${p.first_name} ${p.last_name}` : "");
// For small screens: "Hana A.", or the full name for two students who would look the same.
export function shortNames(students) {
  const short = (p) => `${p.first_name} ${p.last_name.charAt(0)}.`;
  const count = {};
  for (const s of students) count[short(s)] = (count[short(s)] ?? 0) + 1;
  return new Map(students.map((s) => [s.student_id, count[short(s)] > 1 ? fullName(s) : short(s)]));
}
// For lists in alphabetical order, so the order is easy to see.
export const listName = (p) => `${p.last_name}, ${p.first_name}`;

// The students whose name contains what was typed (at least two letters).
export const matchStudents = (students, query) => {
  const q = query.trim().toLowerCase();
  return q.length < 2 ? [] : (students ?? []).filter((s) => fullName(s).toLowerCase().includes(q));
};

// "Aisha Khan" -> ["Aisha", "Khan"]; "Mary Ann Lee" -> ["Mary Ann", "Lee"].
export function splitName(value) {
  const parts = value.trim().split(/\s+/).filter(Boolean);
  if (parts.length < 2) return null;
  return [parts.slice(0, -1).join(" "), parts[parts.length - 1]];
}

// Attendance status → label + pill tone. "Other" is for staff only (e.g. no class that day).
export const ATTENDANCE = {
  on_time: { label: "On time", tone: "success" },
  tardy: { label: "Tardy", tone: "warning" },
  absent: { label: "Absent", tone: "danger" },
  other: { label: "Other", tone: "neutral" },
};

const pad = (n) => String(n).padStart(2, "0");
export const toDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

// Today if it's a Sunday, otherwise the Sunday before.
export function lastSunday(now = new Date()) {
  return toDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() - now.getDay()));
}

// Days as "2027-01-31", without time zones getting in the way.
const parts = (day) => day.split("-").map(Number);
export const addDays = (day, n) => {
  const [y, m, d] = parts(day);
  return toDay(new Date(y, m - 1, d + n));
};
export const dayOfWeek = (day) => {
  const [y, m, d] = parts(day);
  return new Date(y, m - 1, d).getDay(); // 0 = Sunday
};

// The school year runs September to August. Starting points only: the report's dates can be changed.
const QUARTER_NAMES = ["First quarter", "Second quarter", "Third quarter", "Fourth quarter"];
export function schoolQuarters(day) {
  const [y, m] = day.split("-").map(Number);
  const start = m >= 9 ? y : y - 1;
  const ranges = [
    [`${start}-09-01`, `${start}-12-31`],
    [`${start + 1}-01-01`, `${start + 1}-03-31`],
    [`${start + 1}-04-01`, `${start + 1}-06-30`],
    [`${start + 1}-07-01`, `${start + 1}-08-31`],
  ];
  return ranges.map(([from, to], i) => ({ number: i + 1, label: QUARTER_NAMES[i], from, to }));
}

// "2026-09-20" is a calendar day, not a moment: build it in local time so it never shifts.
export function formatDay(day, options = { month: "short", day: "numeric", year: "numeric" }) {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, options);
}

// "Dec 27" or "Dec 27 to Jan 3" for something with a first and last day.
export function formatDays({ first_day, last_day }) {
  const short = (d) => formatDay(d, { month: "short", day: "numeric" });
  return first_day === last_day ? short(first_day) : `${short(first_day)} to ${short(last_day)}`;
}

export function formatDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export function formatDateTime(iso) {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// The whole school year (September to August) around a day.
export function schoolYear(day) {
  const quarters = schoolQuarters(day);
  return { label: "Whole year", from: quarters[0].from, to: quarters[3].to };
}

export const usd = (cents) => (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });

// "$1,250.50" or "50" -> cents; null when it isn't an amount.
export function parseUsd(text) {
  const clean = String(text).replace(/[$,\s]/g, "");
  return /^\d+(\.\d{1,2})?$/.test(clean) ? Math.round(Number(clean) * 100) : null;
}

export const PAYMENT_METHODS = { cash: "Cash", zelle: "Zelle", paypal: "PayPal", card: "Card", check: "Check", other: "Other" };

export const CHARGE_STATUS = {
  paid: { label: "Paid", tone: "success" },
  partial: { label: "Part paid", tone: "warning" },
  due: { label: "Not paid", tone: "warning" },
  overdue: { label: "Overdue", tone: "danger" },
  waived: { label: "Waived", tone: "neutral" },
};

// Skill levels, 1 to 4 (the PDF report uses the same words).
export const LEVELS = { 1: "Starting", 2: "Developing", 3: "On track", 4: "Mastered" };
export const STARS_PER_POINT = 5;

// 0.4 -> "under 1 hour", 5.2 -> "5 hours", 60 -> "3 days"
export function formatHours(hours) {
  if (hours == null) return "–";
  if (hours < 1) return "under 1 hour";
  if (hours < 48) return plural(Math.round(hours), "hour");
  return plural(Math.round(hours / 24), "day");
}

// 150 -> "2 h 30 min"
export function formatMinutes(minutes) {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return [h > 0 && `${h} h`, (m > 0 || h === 0) && `${m} min`].filter(Boolean).join(" ");
}

// "2.5" or "2:30" -> 150 minutes; null when it isn't a time worked in one day.
export function parseHours(text) {
  const clean = text.trim().replace(",", ".");
  const clock = /^(\d{1,2}):([0-5]\d)$/.exec(clean);
  const minutes = clock ? Number(clock[1]) * 60 + Number(clock[2]) : /^\d{0,2}(\.\d{1,2})?$/.test(clean) && clean !== "" ? Math.round(Number(clean) * 60) : 0;
  return minutes >= 1 && minutes <= 1440 ? minutes : null;
}
