// App shell: session, routing, role-aware navigation, and toasts. All data and business
// rules live in the FastAPI backend (see src/api/); views only reflect server state.
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  BookOpen,
  CalendarCheck,
  CalendarRange,
  ChevronDown,
  CircleHelp,
  ClipboardCheck,
  CreditCard,
  GraduationCap,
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
import { ADMIN_ROLES, ROLE_LABELS, homeRouteFor, isAdmin, isPrincipal, isTeacher, useAuth } from "./auth/context";
import { EmptyState, LoadingState, Toast } from "./components/ui";
import { cx } from "./lib/cx";
import { useHashRoute, useResource } from "./lib/hooks";
import AnnouncementsView from "./views/AnnouncementsView";
import AnswersView from "./views/AnswersView";
import ApprovalsView from "./views/ApprovalsView";
import AskView from "./views/AskView";
import AttendanceView from "./views/AttendanceView";
import AuthView from "./views/AuthView";
import ChildrenView from "./views/ChildrenView";
import FamilyNewsletterView from "./views/FamilyNewsletterView";
import FamilyProgressView from "./views/FamilyProgressView";
import ImportView from "./views/ImportView";
import ManageView from "./views/ManageView";
import MessagesView from "./views/MessagesView";
import MyPaymentsView from "./views/MyPaymentsView";
import NewsletterView from "./views/NewsletterView";
import PaymentsView from "./views/PaymentsView";
import PeopleView from "./views/PeopleView";
import ProgressView from "./views/ProgressView";
import ScheduleView from "./views/ScheduleView";
import SignupSheetView from "./views/SignupSheetView";
import TeacherView from "./views/TeacherView";

// auth: needs a session; roles: limited to these roles; guest: only when logged out.
const ROUTES = {
  "": { view: SignupSheetView },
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
  payments: { view: PaymentsView, roles: ["principal", "treasurer"] },
  import: { view: ImportView, roles: ["principal"] },
  answers: { view: AnswersView, roles: ["principal"] },
  messages: { view: MessagesView, auth: true },
  announcements: { view: AnnouncementsView, auth: true },
  // A parent's own pages (staff can be parents too; they reach these from the account menu).
  "my-progress": { view: FamilyProgressView, auth: true },
  "my-payments": { view: MyPaymentsView, auth: true },
  "my-newsletter": { view: FamilyNewsletterView, auth: true },
  ask: { view: AskView, auth: true },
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
  const [rawRoute, navigate] = useHashRoute();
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

  // Logged-in users don't need the login/sign-up screens.
  useEffect(() => {
    if (user && config.guest) navigate(homeRouteFor(user));
  }, [user, config.guest, navigate]);

  let content;
  if (user === undefined) {
    content = <LoadingState label="Checking your session…" />;
  } else if (config.guest) {
    content = user ? null : <AuthView mode={route} navigate={navigate} notify={notify} />;
  } else if ((config.auth || config.roles) && !user) {
    // Log in, then come back here.
    content = <AuthView mode="login" navigate={navigate} notify={notify} next={route} notice="Please log in to continue." />;
  } else if (config.roles && !config.roles.includes(user.role)) {
    content = (
      <EmptyState
        icon={ShieldAlert}
        title="This page isn't available for your account"
        action={
          <button type="button" className="btn btn--primary" onClick={() => navigate(homeRouteFor(user))}>
            Go to my page
          </button>
        }
      >
        You're signed in as {ROLE_LABELS[user.role].toLowerCase()}. Ask the Principal if you need different access.
      </EmptyState>
    );
  } else {
    const View = config.view;
    content = <View key={route} notify={notify} navigate={navigate} onChanged={onChanged} />;
  }

  return (
    <div className="app">
      <div className="app-panel">
        <Header user={user} route={route} navigate={navigate} badges={{ ...alerts.data, approvals: pendingCount + (alerts.data?.removals ?? 0) }} onLogout={async () => {
          await logout();
          navigate("");
          notify("You're logged out.");
        }} />
        <main className="app-main">{content}</main>
      </div>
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

// Nav items per role, with the badge counts that belong to them.
function navItems(user, badges) {
  const schedule = { route: "schedule", label: "Schedule", icon: CalendarRange };
  const messages = { route: "messages", label: "Messages", icon: MessageCircle, badge: badges.messages };
  const attendance = { route: "attendance", label: "Attendance", icon: CalendarCheck };
  const progress = { route: "progress", label: "Progress", icon: TrendingUp };
  const announcements = { route: "announcements", label: "Announcements", icon: Megaphone };
  if (!user) return [schedule];
  if (isAdmin(user)) {
    return [
      { route: "manage", label: "Classes", icon: LayoutGrid },
      { route: "approvals", label: "Approvals", icon: ClipboardCheck, badge: badges.approvals },
      attendance,
      progress,
      isPrincipal(user) && { route: "payments", label: "Payments", icon: CreditCard },
      messages,
      announcements,
      { route: "newsletter", label: "Newsletter", icon: Newspaper },
      isPrincipal(user) && { route: "answers", label: "Answers", icon: CircleHelp },
      { route: "people", label: "People", icon: Users },
      schedule,
    ].filter(Boolean);
  }
  if (isTeacher(user)) {
    return [
      { route: "teacher", label: "My classes", icon: GraduationCap },
      attendance,
      progress,
      { route: "newsletter", label: "Newsletter", icon: Newspaper, badge: badges.newsletters },
      messages,
      announcements,
      schedule,
    ];
  }
  if (user.role === "treasurer") return [{ route: "payments", label: "Payments", icon: CreditCard }, messages, announcements, schedule];
  return [...familyItems(badges), messages, announcements, { route: "ask", label: "Ask", icon: CircleHelp }, schedule];
}

const familyItems = (badges) => [
  { route: "", label: "Sign-up sheet", icon: BookOpen },
  { route: "children", label: "My children", icon: Users },
  { route: "my-progress", label: "Progress", icon: TrendingUp },
  { route: "my-payments", label: "Payments", icon: CreditCard, badge: badges.payments },
  { route: "my-newsletter", label: "Newsletter", icon: Newspaper },
];

// Logged in, every section sits in its own bar under the logo (it scrolls sideways on phones).
function Header({ user, route, navigate, badges, onLogout }) {
  const items = navItems(user, badges);
  const link = (item) => <NavLink key={item.route || "home"} item={item} current={route === item.route} onClick={() => navigate(item.route)} />;
  return (
    <>
      <header className="nav">
        <button type="button" className="brand" onClick={() => navigate(user ? homeRouteFor(user) : "")} title="Home">
          <img className="brand__logo" src={crestLogo} alt="Al Hidayah Academy" width="776" height="294" />
        </button>
        {user ? (
          <AccountMenu user={user} badges={badges} navigate={navigate} onLogout={onLogout} />
        ) : (
          <nav className="nav__links" aria-label="Main">
            {items.map(link)}
            {user === null && (
              <>
                {link({ route: "login", label: "Log in", icon: LogIn })}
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
          {items.map(link)}
        </nav>
      )}
    </>
  );
}

function NavLink({ item, current, onClick }) {
  const Icon = item.icon;
  const ref = useRef(null);
  // On phones the bar scrolls: keep the current section in sight.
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
      <span className="nav__label">{item.label}</span>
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
  // Staff can have children too; their family pages live in this menu.
  const familyLinks = user.role !== "family" ? familyItems(badges) : [];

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
        {familyLinks.length > 0 && (
          <ul className="popover__links">
            {familyLinks.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.route || "home"}>
                  <button type="button" className="popover__link" onClick={() => go(item.route)}>
                    <Icon size={16} aria-hidden="true" />
                    {["", "children"].includes(item.route) ? item.label : `My children's ${item.label.toLowerCase()}`}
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
