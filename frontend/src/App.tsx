import { useState } from "react";
import { roleLabel, useAuth } from "./auth";
import { Icon } from "./components/Illustrations";
import RolePanel from "./components/RolePanel";
import AuditLog from "./pages/AuditLog";
import ChildrenBrowser from "./pages/ChildrenBrowser";
import Dashboard from "./pages/Dashboard";
import Expedientes from "./pages/Expedientes";
import FamiliaPortal from "./pages/FamiliaPortal";
import IdvPanel from "./pages/IdvPanel";
import Landing from "./pages/Landing";
import ForgotPassword from "./pages/ForgotPassword";
import Login from "./pages/Login";
import Register from "./pages/Register";
import Reportes from "./pages/Reportes";
import ResetPassword from "./pages/ResetPassword";
import Matching from "./pages/Matching";
import Verificacion from "./pages/Verificacion";

type Tab = "mi-expediente" | "ninos" | "expedientes" | "verificar" | "identidad" | "matching" | "dashboard" | "reportes" | "audit" | "rol";
type LoginMode = "familia" | "staff";

export default function App() {
  const { user, loading, logout } = useAuth();
  const [tab, setTab] = useState<Tab>("expedientes");
  const [screen, setScreen] = useState<"landing" | "login" | "forgot" | "register">("landing");
  const [forgotId, setForgotId] = useState("");
  // El enlace del correo trae el token en el fragmento (#reset=...): se lee una vez y se borra de la barra.
  const [resetToken, setResetToken] = useState<string | null>(() => {
    const m = /^#reset=([\w-]+)$/.exec(window.location.hash);
    if (m) window.history.replaceState(null, "", window.location.pathname + window.location.search);
    return m ? m[1] : null;
  });
  const [loginMode, setLoginMode] = useState<LoginMode>("familia");
  const [loginUser, setLoginUser] = useState<string | undefined>(undefined);

  if (resetToken) {
    return <ResetPassword token={resetToken} onDone={() => { setResetToken(null); setScreen("login"); }} />;
  }

  if (loading) return <p className="p-8 text-ink/60">Cargando…</p>;

  if (!user) {
    if (screen === "forgot") {
      return <ForgotPassword initialIdentifier={forgotId} onBack={() => setScreen("login")} />;
    }
    if (screen === "register") {
      return <Register onBack={() => setScreen("login")} />;
    }
    if (screen === "landing") {
      return <Landing onLogin={(m, u) => { setLoginMode(m); setLoginUser(u); setScreen("login"); }} />;
    }
    return <Login key={`${loginMode}-${loginUser ?? ""}`} initialMode={loginMode} initialUser={loginUser} onBack={() => setScreen("landing")}
      onForgot={(id) => { setForgotId(id); setScreen("forgot"); }} onRegister={() => setScreen("register")} />;
  }

  const isFamily = user.role === "familia";
  const tabs: { id: Tab; label: string }[] = isFamily
    ? [{ id: "mi-expediente", label: "Mi expediente" }, { id: "ninos", label: "Niñas y niños" }, { id: "rol", label: "Mi rol y permisos" }]
    : [
        { id: "expedientes", label: "Expedientes" },
        ...(user.role !== "auditor" ? [{ id: "verificar" as Tab, label: "Probar verificación" }] : []),
        { id: "identidad" as Tab, label: "Identidad" },
        { id: "matching", label: "Compatibilidad" },
        { id: "dashboard", label: "Eficiencia" },
        { id: "reportes", label: "Reportes" },
        ...(user.role === "supervisor" ? [{ id: "audit" as Tab, label: "Registro de accesos" }] : []),
        { id: "rol", label: "Mi rol y permisos" },
      ];
  const active: Tab = tabs.some((t) => t.id === tab) ? tab : tabs[0].id;

  function leave() {
    logout();
    setScreen("landing");
    setTab("expedientes");
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-brand-100 bg-white/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-3">
          <div className="flex flex-wrap items-center gap-6">
            <p className="flex items-center gap-2 text-lg font-bold text-brand-700"><span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-coral-500 to-sun-500 text-white"><Icon name="heart" size={18} /></span>Adopciones</p>
            <nav className="flex flex-wrap gap-1" aria-label="Secciones">
              {tabs.map((t) => (
                <button key={t.id} onClick={() => setTab(t.id)} aria-current={active === t.id ? "page" : undefined}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${active === t.id ? "bg-brand-50 text-brand-700" : "text-ink/70 hover:bg-brand-50"}`}>
                  {t.label}
                </button>
              ))}
            </nav>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-ink/70">{user.full_name} · {roleLabel[user.role]}</span>
            <button className="btn-ghost" onClick={leave}>Salir</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-6">
        {active === "mi-expediente" && <FamiliaPortal />}
        {active === "ninos" && <ChildrenBrowser />}
        {active === "expedientes" && <Expedientes />}
        {active === "verificar" && <Verificacion />}
        {active === "identidad" && <IdvPanel />}
        {active === "matching" && <Matching />}
        {active === "dashboard" && <Dashboard />}
        {active === "reportes" && <Reportes />}
        {active === "audit" && <AuditLog />}
        {active === "rol" && <RolePanel role={user.role} />}
      </main>
      <footer className="mx-auto max-w-6xl px-6 pb-8 text-xs text-ink/60">
        Prototipo de demostración con datos sintéticos. REJAP simulado. La IA sugiere; la decisión es siempre del profesional.
      </footer>
    </div>
  );
}
