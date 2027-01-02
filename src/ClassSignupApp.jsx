// App shell: session, routing, role-aware navigation, and toasts. All data and business
// rules live in the FastAPI backend (see src/api/); views only reflect server state.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  BookOpen,
  BookOpenCheck,
  CalendarCheck,
  CalendarDays,
  CalendarRange,
  CalendarX,
  ChartColumn,
  ChevronDown,
  CircleHelp,
  Clock,
  ClipboardCheck,
  CreditCard,
  FileUp,
  Globe,
  GraduationCap,
  HandHeart,
  House,
  LayoutGrid,
  LogIn,
  LogOut,
  Megaphone,
  MessageCircle,
  Newspaper,
  ShieldAlert,
  TrendingUp,
  UserPlus,
  Users,
} from "lucide-react";
import crestLogo from "./assets/crest.png";
import { adminApi, alertsApi } from "./api/endpoints";
import { AuthProvider } from "./auth/AuthProvider";
import { ADMIN_ROLES, ROLE_LABELS, isAdmin, isPrincipal, isTeacher, useAuth } from "./auth/context";
import ChatCorner from "./components/ChatCorner";
import { EmptyState, LoadingState, Toast } from "./components/ui";
import { cx } from "./lib/cx";
import { useHashRoute, useResource } from "./lib/hooks";
import AbsencesView from "./views/AbsencesView";
import AnnouncementsView from "./views/AnnouncementsView";
import AnswersView from "./views/AnswersView";
import ApprovalsView from "./views/ApprovalsView";
import AskView from "./views/AskView";
import AttendanceView from "./views/AttendanceView";
import AuthView from "./views/AuthView";
import CalendarView from "./views/CalendarView";
import ConfirmEmailView from "./views/ConfirmEmailView";
import ChildrenView from "./views/ChildrenView";
import EventsView from "./views/EventsView";
import FamilyNewsletterView from "./views/FamilyNewsletterView";
import FamilyProgressView from "./views/FamilyProgressView";
import FrontPageView from "./views/FrontPageView";
import GuideView from "./views/GuideView";
import HomeView from "./views/HomeView";
import ImportView from "./views/ImportView";
import ManageView from "./views/ManageView";
import MessagesView from "./views/MessagesView";
import MyHoursView from "./views/MyHoursView";
import MyPaymentsView from "./views/MyPaymentsView";
import NewsletterView from "./views/NewsletterView";
import PaymentsView from "./views/PaymentsView";
import PeopleView from "./views/PeopleView";
import ProgressView from "./views/ProgressView";
import ReportsView from "./views/ReportsView";
import ScheduleView from "./views/ScheduleView";
import SignupSheetView from "./views/SignupSheetView";
import TeacherView from "./views/TeacherView";
import TimesheetsView from "./views/TimesheetsView";

// auth: needs a session; roles: limited to these roles; guest: only when logged out.
const ROUTES = {
  "": { view: SignupSheetView }, // visitors; anyone logged in goes to their Home
  home: { view: HomeView, auth: true },
  "signup-sheet": { view: SignupSheetView },
  schedule: { view: ScheduleView },
  login: { guest: true },
  signup: { guest: true },
  reset: { guest: true },
  children: { view: ChildrenView, auth: true },
  teacher: { view: TeacherView, roles: ["teacher"] },
  attendance: { view: AttendanceView, roles: ["teacher", ...ADMIN_ROLES] },
  manage: { view: ManageView, roles: ADMIN_ROLES },
  approvals: { view: ApprovalsView, roles: ADMIN_ROLES },
  people: { view: PeopleView, roles: ADMIN_ROLES },
  progress: { view: ProgressView, roles: ["teacher", ...ADMIN_ROLES] },
  newsletter: { view: NewsletterView, roles: ["teacher", ...ADMIN_ROLES] },
  payments: { view: PaymentsView, roles: ["principal"] },
  import: { view: ImportView, roles: ["principal"] },
  "front-page": { view: FrontPageView, roles: ["principal"] },
  answers: { view: AnswersView, roles: ["principal"] },
  messages: { view: MessagesView, auth: true },
  announcements: { view: AnnouncementsView, auth: true },
  calendar: { view: CalendarView },
  events: { view: EventsView, auth: true },
  "my-hours": { view: MyHoursView, roles: ["teacher"] },
  "teacher-hours": { view: TimesheetsView, roles: ["principal"] },
  absences: { view: AbsencesView, auth: true },
  reports: { view: ReportsView, roles: ADMIN_ROLES },
  // A parent's own pages (staff can be parents too; they reach these from the account menu).
  "my-progress": { view: FamilyProgressView, auth: true },
  "my-payments": { view: MyPaymentsView, auth: true },
  "my-newsletter": { view: FamilyNewsletterView, auth: true },
  ask: { view: AskView, auth: true },
  guide: { view: GuideView, auth: true },
  "confirm-email": { view: ConfirmEmailView },
};

const fetchPending = () => adminApi.enrollments({ status: "pending" });

export default function ClassSignupApp() {
  return (
    <AuthProvider>
      <AppShell />
    </AuthProvider>
  );
}

function AppShell() {
  const { user, logout } = useAuth();
  const [rawRoute, navigate, params] = useHashRoute();
  const route = rawRoute in ROUTES ? rawRoute : "";
  const config = ROUTES[route];

  // One toast at a time; a new message restarts the timer so an older one can't cut it short.
  const [toast, setToast] = useState(null);
  const toastTimer = useRef(null);
  const notify = useCallback((text, type = "success") => {
    clearTimeout(toastTimer.current);
    setToast({ text, type });
    toastTimer.current = setTimeout(() => setToast(null), type === "error" ? 6000 : 2800);
  }, []);
  useEffect(() => () => clearTimeout(toastTimer.current), []);

  // Pending-approval count for the nav badge (staff only).
  const pending = useResource(fetchPending, { enabled: isAdmin(user), interval: 20000 });
  const pendingCount = pending.data?.length ?? 0;
  const alerts = useResource(alertsApi.mine, { enabled: !!user, interval: 30000 });
  const { reload: reloadPending } = pending;
  const { reload: reloadAlerts } = alerts;
  const onChanged = useCallback(() => {
    reloadPending();
    reloadAlerts();
  }, [reloadPending, reloadAlerts]);

  // For the Principal's "Portal use": opening the app, or coming back to it, is a visit.
  const userId = user?.id;
  useEffect(() => {
    if (!userId) return undefined;
    const visit = () => document.hidden || alertsApi.visit().catch(() => {}); // never in the way
    visit();
    document.addEventListener("visibilitychange", visit);
    return () => document.removeEventListener("visibilitychange", visit);
  }, [userId]);

  // Logged-in users start on their own Home, and don't need the login/sign-up screens.
  const goHome = !!user && (config.guest || route === "");
  useEffect(() => {
    if (goHome) navigate("home");
  }, [goHome, navigate]);

  const badges = { ...alerts.data, approvals: pendingCount + (alerts.data?.removals ?? 0), pending: pendingCount };
  // Staff work through long lists, so their screens are denser than the parents' ones.
  const compact = user && user.role !== "family";

  let content;
  if (user === undefined) {
    content = <LoadingState label="Checking your session…" />;
  } else if (goHome) {
    content = null;
  } else if (config.guest) {
    content = <AuthView mode={route} navigate={navigate} notify={notify} />;
  } else if ((config.auth || config.roles) && !user) {
    // Log in, then come back here.
    content = <AuthView mode="login" navigate={navigate} notify={notify} next={route} notice="Please log in to continue." />;
  } else if (config.roles && !config.roles.includes(user.role)) {
    content = (
      <EmptyState
        icon={ShieldAlert}
        title="This page isn't available for your account"
        action={
          <button type="button" className="btn btn--primary" onClick={() => navigate("home")}>
            Go to Home
          </button>
        }
      >
        You're signed in as {ROLE_LABELS[user.role].toLowerCase()}. Ask the Principal if you need different access.
      </EmptyState>
    );
  } else {
    const View = config.view;
    content = <View key={route + (params.get("new") ?? "")} notify={notify} navigate={navigate} params={params} onChanged={onChanged} alerts={badges} />;
  }

  return (
    <div className={cx("app", user && "app--signed-in", compact && "app--compact")}>
      <div className="app-panel">
        <Header user={user} route={route} navigate={navigate} badges={badges} onLogout={async () => {
          await logout();
          navigate("");
          notify("You're logged out.");
        }} />
        <main className="app-main">{content}</main>
      </div>
      {user && route !== "ask" && <ChatCorner key={user.id} user={user} notify={notify} navigate={navigate} />}
      <div className="toast-region">
        {toast && (
          <Toast tone={toast.type} onClose={toast.type === "error" ? () => setToast(null) : undefined}>
            {toast.text}
          </Toast>
        )}
      </div>
    </div>
  );
}

const page = (route, label, icon, badge) => ({ route, label, icon, badge });

// The menu: up to five sections per role, each with one or more pages. A section's first page
// opens when it's chosen; the others appear in a second row. `short` is the label on phones.
function menuFor(user, badges) {
  const home = { label: "Home", icon: House, pages: [page("home", "Home", House)] };
  const schedule = page("schedule", "Schedule", CalendarRange);
  const messages = page("messages", "Messages", MessageCircle, badges.messages);
  const attendance = page("attendance", "Attendance", CalendarCheck);
  const progress = page("progress", "Progress", TrendingUp);
  const announcements = page("announcements", "Announcements", Megaphone);
  const calendar = page("calendar", "Calendar", CalendarDays);
  const events = page("events", "Event sign-up", HandHeart);
  const newsletter = page("newsletter", "Newsletter", Newspaper, badges.newsletters);
  const payments = { label: "Payments", icon: CreditCard, pages: [page("payments", "Payments", CreditCard, badges.payment_notices)] };
  const messagesOnly = { label: "Messages", icon: MessageCircle, pages: [messages] };

  if (isAdmin(user)) {
    return [
      home,
      { label: "Students", icon: Users, pages: [attendance, progress, page("reports", "Reports", ChartColumn)] },
      { label: "Classes", icon: LayoutGrid, pages: [page("manage", "All classes", LayoutGrid), page("approvals", "Approvals", ClipboardCheck, badges.approvals), schedule] },
      isPrincipal(user) && payments,
      {
        label: "Communication",
        short: "Messages",
        icon: MessageCircle,
        pages: [messages, announcements, newsletter, calendar, events, isPrincipal(user) && page("answers", "Answers", CircleHelp)].filter(Boolean),
      },
      { label: "School", icon: Globe, sidebarOnly: true, pages: schoolPages(user, badges) },
    ].filter(Boolean);
  }
  if (isTeacher(user)) {
    return [
      home,
      { label: "Attendance", icon: CalendarCheck, pages: [attendance] },
      { label: "Classes", icon: GraduationCap, pages: [page("teacher", "My classes", GraduationCap), progress, schedule, badges.has_timesheet && page("my-hours", "My hours", Clock)].filter(Boolean) },
      messagesOnly,
      { label: "School news", icon: Newspaper, pages: [newsletter, announcements, calendar, events] },
    ];
  }
  const [children, myProgress, absences, sheet, myPayments, myNewsletter] = familyPages(badges);
  return [
    home,
    { label: "My children", icon: Users, pages: [children, myProgress, absences, sheet] },
    { label: "Payments", icon: CreditCard, pages: [myPayments] },
    messagesOnly,
    { label: "School news", icon: Megaphone, pages: [announcements, myNewsletter, calendar, events, schedule] },
  ];
}

// Opened now and then: in the sidebar on computers, and in the account menu.
const schoolPages = (user, badges) =>
  [
    page("people", "People and accounts", Users),
    isPrincipal(user) && page("teacher-hours", "Teacher hours", Clock, badges.timesheets),
    isPrincipal(user) && page("import", "Import from Excel", FileUp),
    isPrincipal(user) && page("front-page", "Front page", Globe),
  ].filter(Boolean);

const familyPages = (badges) => [
  page("children", "My children", Users),
  page("my-progress", "Child profile", TrendingUp),
  page("absences", "Report an absence", CalendarX),
  page("signup-sheet", "Sign-up sheet", BookOpen),
  page("my-payments", "Payments", CreditCard, badges.payments),
  page("my-newsletter", "Newsletter", Newspaper),
];

// Logged in, the menu is a sidebar on computers, a row under the logo on tablets, and a bar at the
// bottom of the screen on phones. CSS shows one of them (see "Sidebar" in screens.css).
function Header({ user, route, navigate, badges, onLogout }) {
  const menu = user ? menuFor(user, badges) : [];
  const section = menu.find((s) => s.pages.some((p) => p.route === route));
  const rowMenu = menu.filter((s) => !s.sidebarOnly);
  const link = (item) => <NavLink key={item.route} item={item} current={route === item.route} onClick={() => navigate(item.route)} />;
  return (
    <>
      {user && (
        <aside className="sidebar">
          <button type="button" className="sidebar__brand" onClick={() => navigate("home")} title="Home">
            <img src={crestLogo} alt="Al Hidayah Academy" width="776" height="294" />
          </button>
          <nav aria-label="Main">
            {menu.map((s) =>
              s.pages.length === 1 ? (
                link({ ...s.pages[0], label: s.label })
              ) : (
                <div key={s.label} className="sidebar__group" role="group" aria-label={s.label}>
                  <p className="sidebar__heading" aria-hidden="true">
                    {s.label}
                  </p>
                  {s.pages.map(link)}
                </div>
              )
            )}
            {link(page("guide", "Guide", BookOpenCheck))}
          </nav>
        </aside>
      )}
      <header className="nav">
        <button type="button" className="brand" onClick={() => navigate(user ? "home" : "")} title="Home">
          <img className="brand__logo" src={crestLogo} alt="Al Hidayah Academy" width="776" height="294" />
        </button>
        {user ? (
          <div className="nav__account">
            <AccountMenu user={user} badges={badges} navigate={navigate} onLogout={onLogout} />
          </div>
        ) : (
          <nav className="nav__links" aria-label="Main">
            {link(page("schedule", "Schedule", CalendarRange))}
            {link(page("calendar", "Calendar", CalendarDays))}
            {user === null && (
              <>
                {link(page("login", "Log in", LogIn))}
                <button type="button" className="btn btn--primary btn--sm nav__cta" onClick={() => navigate("signup")}>
                  <UserPlus size={15} aria-hidden="true" />
                  <span className="nav__label">Sign up</span>
                </button>
              </>
            )}
          </nav>
        )}
      </header>
      {user && (
        <nav className="section-nav" aria-label="Main">
          {rowMenu.map((s) => (
            <NavLink
              key={s.label}
              item={{ ...s, badge: s.pages.reduce((n, p) => n + (p.badge ?? 0), 0) }}
              current={s === section}
              onClick={() => navigate(s.pages[0].route)}
            />
          ))}
        </nav>
      )}
      {section?.pages.length > 1 && !section.sidebarOnly && (
        <nav className="sub-nav" aria-label={section.label}>
          {section.pages.map(link)}
        </nav>
      )}
    </>
  );
}

function NavLink({ item, current, onClick }) {
  const Icon = item.icon;
  const ref = useRef(null);
  // A row that scrolls sideways keeps the current page in sight.
  useEffect(() => {
    if (current) ref.current?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [current]);
  return (
    <button
      ref={ref}
      type="button"
      className={cx("nav__link", current && "is-current")}
      onClick={onClick}
      aria-current={current ? "page" : undefined}
    >
      <Icon size={17} aria-hidden="true" />
      <span className={cx("nav__label", item.short && "nav__label--full")}>{item.label}</span>
      {item.short && (
        <span className="nav__label nav__label--short">
          {item.short}
        </span>
      )}
      {item.badge > 0 && (
        <span className="nav__badge" aria-label={`${item.badge} waiting`}>
          {item.badge}
        </span>
      )}
    </button>
  );
}

// Account button + popover: who you are, a few links, and log out.
function AccountMenu({ user, badges, navigate, onLogout }) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);
  const triggerRef = useRef(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (e) => {
      if (!rootRef.current?.contains(e.target)) setOpen(false);
    };
    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const go = (route) => {
    setOpen(false);
    navigate(route);
  };
  // Things staff open now and then, and their family pages: staff can have children here too.
  const links = [
    page("guide", "How to use the portal", BookOpenCheck),
    ...(isAdmin(user) ? schoolPages(user, badges) : []),
    ...(user.role === "family"
      ? []
      : familyPages(badges).map((p) => (["children", "signup-sheet", "absences"].includes(p.route) ? p : { ...p, label: p.route === "my-progress" ? "My children's profiles" : `My children's ${p.label.toLowerCase()}` }))),
  ];

  return (
    <div className="account" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className={cx("account__trigger", open && "is-open")}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="account__avatar" aria-hidden="true">
          {user.first_name[0]}
          {user.last_name[0]}
        </span>
        <span className="account__name">{user.first_name}</span>
        <ChevronDown className="account__chevron" size={15} aria-hidden="true" />
        <span className="sr-only">Account menu</span>
      </button>
      <div id={panelId} className={cx("popover", open && "is-open")} role="group" aria-label="Account" inert={!open}>
        <div className="popover__head">
          <p className="popover__title">
            {user.first_name} {user.last_name}
          </p>
          <p className="popover__desc">{user.email}</p>
          <span className="status-pill status-pill--info">{ROLE_LABELS[user.role]}</span>
        </div>
        {links.length > 0 && (
          <ul className="popover__links">
            {links.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.route}>
                  <button type="button" className="popover__link" onClick={() => go(item.route)}>
                    <Icon size={16} aria-hidden="true" />
                    {item.label}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
        <button type="button" className="btn btn--ghost btn--block" onClick={onLogout}>
          <LogOut size={16} aria-hidden="true" />
          Log out
        </button>
      </div>
    </div>
  );
}
