import "@fontsource/geist-sans/400.css";
import "@fontsource/geist-sans/500.css";
import "@fontsource/geist-sans/600.css";
import "@fontsource/geist-mono/400.css";
import "@fontsource/instrument-serif/400-italic.css";
import "./styles.css";

import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Logo, navigate } from "./components/ui";
import { Dashboard } from "./pages/Dashboard";
import { Landing } from "./pages/Landing";

function usePath(): string {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const update = () => setPath(window.location.pathname);
    window.addEventListener("popstate", update);
    return () => window.removeEventListener("popstate", update);
  }, []);
  return path;
}

function App() {
  const path = usePath();
  const dashboard = /^\/d\/([a-z0-9]{12})\/?$/.exec(path);
  if (dashboard) return <Dashboard key={dashboard[1]} id={dashboard[1]!} />;
  if (path === "/" || path === "/index.html") return <Landing />;
  return (
    <div className="gate">
      <Logo />
      <h1>Page not found</h1>
      <button type="button" className="btn ghost" onClick={() => navigate("/")}>
        Go home
      </button>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
