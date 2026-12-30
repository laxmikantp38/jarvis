import { ComputerActivity } from "../ComputerActivity";
import { HandsFree } from "../HandsFree";
import { PowerSwitch } from "../PowerSwitch";
import { RoleSwitch } from "../RoleSwitch";
import { TeamChip } from "./TeamChip";

/** The states at the left of the footer: computer, system, team, microphone and computer control. */
export function StatusGroup() {
  return (
    <div role="group" aria-label="Status" data-testid="status-group" className="flex shrink-0 items-center gap-1.5">
      <RoleSwitch />
      <PowerSwitch />
      <TeamChip />
      <HandsFree />
      <ComputerActivity />
    </div>
  );
}
