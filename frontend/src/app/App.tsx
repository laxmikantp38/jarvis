import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Card } from "../components/ui";
import { LiveProvider } from "../lib/live";
import { Activity } from "../pages/Activity";
import { AiControl } from "../pages/AiControl";
import { Alarms } from "../pages/Alarms";
import { AlarmBanner } from "../pages/alarms/Banner";
import { Approvals } from "../pages/Approvals";
import { Automations } from "../pages/Automations";
import { Calendar } from "../pages/Calendar";
import { CommandCenter } from "../pages/CommandCenter";
import { Creator } from "../pages/Creator";
import { Desktop } from "../pages/Desktop";
import { Dev } from "../pages/Dev";
import { Notifications } from "../pages/Notifications";
import { Office } from "../pages/Office";
import { Projects } from "../pages/Projects";
import { Reports } from "../pages/Reports";
import { Settings } from "../pages/Settings";
import { Social } from "../pages/Social";
import { Chiku } from "../pages/Chiku";
import { Studio } from "../pages/Studio";
import { TaskManager } from "../pages/TaskManager";
import { Team } from "../pages/Team";
import { Workspace } from "../pages/Workspace";
import { Workspaces } from "../pages/Workspaces";
import { Boundary } from "./Boundary";
import { Shell } from "./Shell";

function NotFound() {
  return (
    <Card title="Not found">
      <p className="text-sm text-ink-dim">
        There is nothing at this address. <Link className="text-cyan underline" to="/">Back to the Command Center</Link>.
      </p>
    </Card>
  );
}

function Routed() {
  return (
    <Routes>
      <Route index element={<CommandCenter />} />
      <Route path="approvals" element={<Approvals />} />
      <Route path="office/*" element={<Office />} />
      <Route path="ai/*" element={<AiControl />} />
      <Route path="projects/*" element={<Projects />} />
      <Route path="calendar/*" element={<Calendar />} />
      <Route path="tasks/*" element={<TaskManager />} />
      <Route path="team/*" element={<Team />} />
      <Route path="notifications/*" element={<Notifications />} />
      <Route path="settings/*" element={<Settings />} />
      <Route path="reports/*" element={<Reports />} />
      <Route path="alarms/*" element={<Alarms />} />
      <Route path="automations/*" element={<Automations />} />
      <Route path="dev/*" element={<Dev />} />
      <Route path="desktop/*" element={<Desktop />} />
      <Route path="development/*" element={<Navigate to="/dev" replace />} />
      <Route path="content/*" element={<Studio />} />
      <Route path="workspaces/*" element={<Workspaces />} />
      <Route path="w/:key/*" element={<Workspace />} />
      <Route path="social/*" element={<Social />} />
      <Route path="chiku/*" element={<Chiku />} />
      <Route path="creator/*" element={<Creator />} />
      <Route path="activity/*" element={<Activity />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

export function App() {
  const { pathname } = useLocation();
  return (
    <LiveProvider>
      <Shell>
        <AlarmBanner />
        {/* Keyed on the path so an error card never follows the owner to another page. */}
        <Boundary key={pathname}>
          <Routed />
        </Boundary>
      </Shell>
    </LiveProvider>
  );
}
