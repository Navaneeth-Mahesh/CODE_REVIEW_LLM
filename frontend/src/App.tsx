import { AnimatePresence, MotionConfig } from "framer-motion";
import { lazy, Suspense, useState } from "react";
import { Link, Navigate, Route, Routes } from "react-router-dom";
import { Empty, Loading } from "./components/common/States";
import Analysis from "./pages/Analysis";
import Splash from "./pages/Splash";
import Welcome from "./pages/Welcome";

const Workspace = lazy(() => import("./pages/Workspace"));

function seenSplash() {
  try { return sessionStorage.getItem("cc-splash") === "1"; } catch { return false; }
}

export default function App() {
  const [splash, setSplash] = useState(() => !seenSplash());
  const done = () => {
    try { sessionStorage.setItem("cc-splash", "1"); } catch { /* private mode */ }
    setSplash(false);
  };
  return (
    <MotionConfig reducedMotion="user">
      <AnimatePresence>{splash && <Splash onDone={done} />}</AnimatePresence>
      <Suspense fallback={<Loading label="Opening workspace" />}>
        <Routes>
          <Route path="/" element={<Welcome />} />
          <Route path="/projects/:projectId" element={<Analysis />} />
          <Route path="/projects/:projectId/workspace/:tab?" element={<Workspace />} />
          <Route path="/welcome" element={<Navigate to="/" replace />} />
          <Route path="*" element={<main className="mx-auto mt-24"><Empty title="This page does not exist"><Link className="link-path" to="/">Go to the start page</Link></Empty></main>} />
        </Routes>
      </Suspense>
    </MotionConfig>
  );
}
