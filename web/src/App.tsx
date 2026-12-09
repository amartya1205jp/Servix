import { lazy, Suspense, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import Landing from "./landing/Landing";
import { CockpitLoader, LoadErrorBoundary } from "./components/CockpitLoader";

const CockpitLayout = lazy(() => import("./cockpit/Layout"));
const Overview = lazy(() => import("./cockpit/Overview"));
const Inbox = lazy(() => import("./cockpit/Inbox"));
const Samples = lazy(() => import("./cockpit/Samples"));
const Activity = lazy(() => import("./cockpit/Activity"));
const Settings = lazy(() => import("./cockpit/Settings"));
const Appointments = lazy(() => import("./cockpit/Lists").then((m) => ({ default: m.Appointments })));
const Escalations = lazy(() => import("./cockpit/Lists").then((m) => ({ default: m.Escalations })));
const Sales = lazy(() => import("./cockpit/Lists").then((m) => ({ default: m.Sales })));
const info = (name: "About" | "Privacy" | "Terms" | "Cookies" | "HelpCentre" | "Support") =>
  lazy(() => import("./pages/Info").then((m) => ({ default: m[name] })));
const About = info("About"), Privacy = info("Privacy"), Terms = info("Terms"), Cookies = info("Cookies"),
  HelpCentre = info("HelpCentre"), Support = info("Support");

function Loading() {
  const { pathname } = useLocation();
  if (pathname.startsWith("/app")) return <CockpitLoader pathname={pathname} />;
  return <div className="grid h-screen place-items-center bg-paper text-[14px] text-ink-3">Loading Servix…</div>;
}

function ScrollTop() {
  const { pathname, hash } = useLocation();
  useEffect(() => { if (!hash && !pathname.startsWith("/app")) window.scrollTo(0, 0); }, [pathname, hash]);
  // Keep the page behind overscroll in step with the area: obsidian in the cockpit, default on the website.
  useEffect(() => { document.documentElement.style.background = pathname.startsWith("/app") ? "#08090d" : ""; }, [pathname]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <ScrollTop />
      <LoadErrorBoundary>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/about" element={<About />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/cookies" element={<Cookies />} />
          <Route path="/help" element={<HelpCentre />} />
          <Route path="/support" element={<Support />} />
          <Route path="/app" element={<CockpitLayout />}>
            <Route index element={<Navigate to="inbox" replace />} />
            <Route path="inbox" element={<Inbox />} />
            <Route path="inbox/:threadId" element={<Inbox />} />
            <Route path="samples" element={<Samples />} />
            <Route path="samples/:sampleId" element={<Samples />} />
            <Route path="overview" element={<Overview />} />
            <Route path="appointments" element={<Appointments />} />
            <Route path="escalations" element={<Escalations />} />
            <Route path="sales" element={<Sales />} />
            <Route path="activity" element={<Activity />} />
            <Route path="settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/app/inbox" replace />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
      </LoadErrorBoundary>
    </BrowserRouter>
  );
}
