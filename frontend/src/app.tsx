import { lazy, Suspense, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, Route, Routes, useLocation, useNavigate, useOutletContext } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Bell, ClipboardList, Eye, EyeOff, FileUp, History, House, Layers, LogOut, Map, Menu, Play, Plus, Repeat2, ScanSearch, UserRound, Users, Workflow } from "lucide-react";
import { ApiError, api, type Role, type User, useWrite } from "./api";
import { ComplaintCreate, ComplaintList, ComplaintView } from "./complaints";

import { ErrorPage, Failure, Heading, label, Loading, textField } from "./ui";

const sessionKey = ["/api/auth/me"] as const;
const Dashboard = lazy(() => import("./dashboard").then(({ Dashboard }) => ({ default: Dashboard })));
const Check = lazy(() => import("./dashboard").then(({ Check }) => ({ default: Check })));
const ClusterList = lazy(() => import("./intelligence").then(({ ClusterList }) => ({ default: ClusterList })));
const ClusterView = lazy(() => import("./intelligence").then(({ ClusterView }) => ({ default: ClusterView })));
const Repeats = lazy(() => import("./intelligence").then(({ Repeats }) => ({ default: Repeats })));
const Alerts = lazy(() => import("./intelligence").then(({ Alerts }) => ({ default: Alerts })));
const Heatmap = lazy(() => import("./intelligence").then(({ Heatmap }) => ({ default: Heatmap })));
const Profile = lazy(() => import("./settings").then(({ Profile }) => ({ default: Profile })));
const Admin = lazy(() => import("./settings").then(({ Admin }) => ({ default: Admin })));

export function useUser() {
  return useOutletContext<User>();
}

function signInDestination(returnTo: unknown) {
  return typeof returnTo === "string" && /^\/(?![\/\\])/.test(returnTo) ? returnTo : "/complaints";
}

function Brand() {
  return <><span className="rs-brand-mark"><Activity size={22} aria-hidden="true" /></span>RootSignal</>;
}

function WakeStatus({ showLoading = true }: { showLoading?: boolean }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 4000);
    return () => window.clearTimeout(timer);
  }, []);
  if (slow) return <p className="rs-wake" role="status">Waking the server, this can take up to a minute</p>;
  return showLoading ? <Loading /> : null;
}

function Credentials({ register = false }: { register?: boolean }) {
  const [showPassword, setShowPassword] = useState(false);
  const client = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const destination = signInDestination(location.state?.from);
  const mutation = useWrite(async (values: FormData) => {
    const email = textField(values, "email").trim();
    const password = textField(values, "password");
    if (register) {
      await api<User>("/api/auth/register", "POST", { email, password, name: textField(values, "name").trim() });
    }
    return api<User>("/api/auth/login", "POST", { email, password });
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    mutation.mutate(new FormData(event.currentTarget), {
      onSuccess: (user) => {
        client.removeQueries({ predicate: (q) => q.queryKey[0] !== sessionKey[0] });
        client.setQueryData(sessionKey, user);
        navigate(destination, { replace: true });
      },
    });
  }
  return <main className="rs-auth">
    <section className="rs-auth-form rs-panel">
      <span className="rs-brand"><Brand /></span>
      <Heading title={register ? "Create a citizen account" : "Sign in to RootSignal"}>File, track, and investigate municipal complaints.</Heading>
      <form className="rs-form" onSubmit={submit}>
        {register && <label>Full name<input name="name" autoComplete="name" required maxLength={100} /></label>}
        <label>Email<input name="email" type="email" autoComplete="username" required /></label>
        <div className="field">
          <label htmlFor="auth-password">Password</label>
          <div className="rs-password-field">
            <input id="auth-password" name="password" type={showPassword ? "text" : "password"} autoComplete={register ? "new-password" : "current-password"} minLength={register ? 12 : undefined} maxLength={128} aria-describedby={register ? "auth-password-hint" : undefined} required />
            <button className="rs-password-toggle" type="button" onClick={() => setShowPassword(visible => !visible)} aria-label={showPassword ? "Hide password" : "Show password"} title={showPassword ? "Hide password" : "Show password"}>
              {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
            </button>
          </div>
          {register && <p className="field-hint" id="auth-password-hint">Use at least 12 characters.</p>}
        </div>
        <Failure error={mutation.error} />
        {mutation.isPending && <WakeStatus showLoading={false} />}
        <button className="rs-btn rs-btn-primary" disabled={mutation.isPending}>{mutation.isPending ? "Please wait…" : register ? "Create account" : "Sign in"}</button>
      </form>
      <Link to={register ? "/login" : "/register"} state={location.state}>{register ? "Back to sign in" : "Create a citizen account"}</Link>
    </section>
    <p className="rs-auth-note">Demo data is synthetic.</p>
  </main>;
}

function Session({ required = true }: { required?: boolean }) {
  const location = useLocation();
  const session = useQuery({
    queryKey: sessionKey,
    queryFn: async ({ signal }) => {
      try {
        return await api<User>("/api/auth/me", "GET", undefined, signal);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 0,
  });
  if (session.isPending) return <main className="rs-session-state"><WakeStatus /></main>;
  if (session.isError) return <main className="rs-session-state"><Failure error={session.error} retry={() => void session.refetch()} /></main>;
  if (required && !session.data) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  if (!required && session.data) return <Navigate to={signInDestination(location.state?.from)} replace />;
  return <Outlet context={session.data} />;
}

const home = { to: "/", name: "Home", icon: House, end: true };
const checkComplaint = { to: "/check", name: "Check a complaint", icon: ScanSearch };
const citizenNavigation = [{ name: "", items: [
  home,
  { to: "/complaints/new", name: "File a complaint", icon: Plus },
  { to: "/complaints", name: "My complaints", icon: ClipboardList },
] }];
const staffNavigation = [
  { name: "Overview", items: [home, checkComplaint] },
  { name: "Investigate", items: [
    { to: "/clusters", name: "Recurring problems", icon: Layers },
    { to: "/repeats", name: "Reopened issues", icon: Repeat2 },
    { to: "/alerts", name: "Alerts", icon: Bell },
    { to: "/heatmap", name: "Ward heatmap", icon: Map },
  ] },
  { name: "Manage", items: [{ to: "/complaints", name: "All complaints", icon: ClipboardList }] },
];
const adminNavigation = { name: "Admin", items: [
  { to: "/admin/users", name: "Users", icon: Users },
  { to: "/admin/departments", name: "Departments", icon: Workflow },
  { to: "/admin/wards", name: "Wards", icon: Map },
  { to: "/admin/import", name: "Import CSV", icon: FileUp },
  { to: "/admin/audit", name: "Audit log", icon: History },
  { to: "/admin", name: "Run analysis", icon: Play, end: true },
] };

function Layout() {
  const user = useUser();
  const client = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();
  const [menu, setMenu] = useState(false);
  const navigation = user.role === "citizen" ? citizenNavigation
    : user.role === "admin" ? [...staffNavigation, adminNavigation] : staffNavigation;
  const signOut = useWrite(() => api<void>("/api/auth/logout", "POST"));
  useEffect(() => { setMenu(false); }, [location.pathname]);
  useEffect(() => {
    if (location.hash) return;
    window.scrollTo(0, 0);
    document.getElementById("main-content")?.focus({ preventScroll: true });
  }, [location.pathname, location.hash]);

  async function clearSession() {
    await client.cancelQueries();
    client.setQueryData(sessionKey, null);
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== sessionKey[0] });
    navigate("/login", { replace: true });
  }
  return <div className="rs-app">
    <a href="#main-content" className="rs-skip">Skip to content</a>
    <header className="rs-sidebar" data-open={menu}>
      <div className="rs-sidebar-top">
        <Link className="rs-brand" to="/"><Brand /></Link>
        <button type="button" className="rs-menu-toggle" aria-label="Toggle navigation" aria-expanded={menu} aria-controls="sidebar-menu" onClick={() => setMenu(!menu)}><Menu size={20} aria-hidden="true" /></button>
      </div>
      <div className="rs-sidebar-menu" id="sidebar-menu">
        <p className="rs-role-tag">{label(user.role)}</p>
        <nav className="rs-nav" aria-label="Main navigation">
          {navigation.map(({ name, items }) => <div className="rs-nav-group" key={name} role={name ? "group" : undefined} aria-label={name || undefined}>
            {name && <p className="rs-nav-label" aria-hidden="true">{name}</p>}
            {items.map(({ to, name: itemName, icon: Icon, end }: { to: string; name: string; icon: typeof House; end?: boolean }) =>
              <NavLink end={end || (user.role === "citizen" && to === "/complaints" && location.pathname === "/complaints/new")} key={to} to={to}><Icon size={18} aria-hidden="true" />{itemName}</NavLink>)}
          </div>)}
        </nav>
        <div className="rs-account">
          <NavLink to="/profile"><UserRound size={17} aria-hidden="true" /><span>{user.name}</span></NavLink>
          <button type="button" disabled={signOut.isPending} onClick={() => signOut.mutate(undefined, {
            onSuccess: clearSession,
            onError: (error) => { if (error instanceof ApiError && error.status === 401) void clearSession(); },
          })}><LogOut size={17} aria-hidden="true" />{signOut.isPending ? "Signing out…" : "Sign out"}</button>
        </div>
      </div>
    </header>
    <main className="rs-main" id="main-content" tabIndex={-1}>
      <Failure error={signOut.error} />
      <Suspense fallback={<Loading />}><Outlet context={user} /></Suspense>
      <footer className="rs-page-footer">Demo data is synthetic. Reopened-issue flags are candidates for officer review.</footer>
    </main>
  </div>;
}

function Permit({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const user = useUser();
  return roles.includes(user.role) ? children : <Navigate to="/403" replace />;
}

export function App() {
  const staff: Role[] = ["officer", "admin"];
  return <Routes>
    <Route path="/403" element={<ErrorPage status={403} />} />
    <Route path="/500" element={<ErrorPage status={500} />} />
    <Route element={<Session required={false} />}>
      <Route path="/login" element={<Credentials key="login" />} />
      <Route path="/register" element={<Credentials key="register" register />} />
    </Route>
    <Route element={<Session />}>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="/complaints" element={<ComplaintList />} />
        <Route path="/complaints/new" element={<ComplaintCreate />} />
        <Route path="/complaints/:id" element={<ComplaintView />} />
        <Route path="/check" element={<Check />} />
        <Route path="/clusters" element={<Permit roles={staff}><ClusterList /></Permit>} />
        <Route path="/clusters/:id" element={<Permit roles={staff}><ClusterView /></Permit>} />
        <Route path="/repeats" element={<Permit roles={staff}><Repeats /></Permit>} />
        <Route path="/alerts" element={<Permit roles={staff}><Alerts /></Permit>} />
        <Route path="/heatmap" element={<Permit roles={staff}><Heatmap /></Permit>} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/admin/*" element={<Permit roles={["admin"]}><Admin /></Permit>} />
        <Route path="*" element={<><Heading title="Page not found" /><Link className="rs-btn rs-btn-primary" to="/complaints">Go to complaints</Link></>} />
      </Route>
    </Route>
  </Routes>;
}
