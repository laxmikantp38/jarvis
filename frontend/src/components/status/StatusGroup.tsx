import { ComputerActivity } from "../ComputerActivity";
import { HandsFree } from "../HandsFree";
import { PowerSwitch } from "../PowerSwitch";
import { RoleSwitch } from "../RoleSwitch";
import { CameraChip } from "./CameraChip";
import { EmergencyStop } from "./EmergencyStop";
import { TeamChip } from "./TeamChip";

/** The one compact status group: computer, system, the three indicators and the emergency stop. */
export function StatusGroup() {
  return (
    <div role="group" aria-label="Status" data-testid="status-group" className="flex shrink-0 items-center gap-1 2xl:gap-1.5">
      <RoleSwitch />
      <PowerSwitch />
      <TeamChip />
      <HandsFree />
      <CameraChip />
      <ComputerActivity />
      <EmergencyStop />
    </div>
  );
}
