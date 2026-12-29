import React, { useEffect, useState } from "react";
import { TopBar } from "./components/TopBar";
import { AccountPage } from "./pages/AccountPage";
import { LabPage } from "./pages/LabPage";
import { LandingPage } from "./pages/LandingPage";
import { LegalPage } from "./pages/LegalPages";
import { TrustPage } from "./pages/TrustPage";
import { WorkspacePage } from "./pages/WorkspacePage";

function getCurrentPath(): string {
  const p = window.location.pathname;
  if (p === "/plan" || p === "/lab" || p === "/account" || p === "/trust" || p === "/privacy" || p === "/terms") return p;
  return "/";
}

export const App: React.FC = () => {
  const [route, setRoute] = useState<string>(getCurrentPath);
  const [lens, setLens] = useState<"executive" | "math">("executive");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [meta, setMeta] = useState<{
    budgetInr: number;
    vertical: string | null;
    mode: "LIVE" | "REPLAY" | "DEGRADED_MODE";
    conflictCount: number;
  }>({
    budgetInr: 1_000_000,
    vertical: "skincare_beauty",
    mode: "LIVE",
    conflictCount: 0,
  });

  useEffect(() => {
    const onPop = () => setRoute(getCurrentPath());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = (path: string) => {
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    setRoute(path);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <>
      {route !== "/" && route !== "/lab" && route !== "/account" && <TopBar
        route={route}
        onNavigate={navigate}
        budgetInr={meta.budgetInr}
        vertical={meta.vertical}
        mode={meta.mode}
        lens={lens}
        onLensChange={setLens}
        drawerOpen={drawerOpen}
        onToggleDrawer={() => setDrawerOpen((v) => !v)}
        conflictCount={meta.conflictCount}
      />}

      {route === "/" ? (
        <LandingPage onNavigate={navigate} />
      ) : route === "/lab" ? (
        <LabPage onNavigate={navigate} />
      ) : route === "/account" ? (
        <AccountPage onNavigate={navigate} />
      ) : route === "/trust" ? (
        <TrustPage onNavigate={navigate} />
      ) : route === "/privacy" ? (
        <LegalPage kind="privacy" onNavigate={navigate} />
      ) : route === "/terms" ? (
        <LegalPage kind="terms" onNavigate={navigate} />
      ) : (
        <WorkspacePage
          lens={lens}
          drawerOpen={drawerOpen}
          onDrawerOpenChange={setDrawerOpen}
          onPlanStateSync={setMeta}
          onNavigate={navigate}
        />
      )}
    </>
  );
};

export default App;
