import { CloseButton, Modal } from "../../components/Modal";
import type { Shown } from "./data";
import { Panel } from "./Panel";

/** One team member's details in the middle of the screen, wherever they were clicked. */
export function MemberModal({ member, onClose }: { member: Shown; onClose: () => void }) {
  return (
    <Modal label={`${member.name}, ${member.title}`} onClose={onClose} className="scroll w-[620px] overflow-y-auto p-4">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-display text-lg font-bold">Team member</h2>
        <CloseButton onClick={onClose} />
      </div>
      <div style={{ zoom: 1.2 }}><Panel key={member.key} member={member} /></div>
    </Modal>
  );
}
