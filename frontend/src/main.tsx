import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { Boundary } from "./app/Boundary";
import { App } from "./app/App";
import "./index.css";
import "./life.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      {/* Last-resort guard for the shell itself; each page has its own boundary in App. */}
      <Boundary>
        <App />
      </Boundary>
    </BrowserRouter>
  </React.StrictMode>,
);

// The installable desktop app: a network-only service worker (public/sw.js), never in dev or tests.
if ("serviceWorker" in navigator && location.port !== "5173") {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => undefined);
  });
}
