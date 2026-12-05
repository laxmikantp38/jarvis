import { useMotion } from "../../lib/motion";

/** An occasional soft band of light crossing the backdrop. It sits behind the cards and never moves them. */
export function Sweep() {
  const on = useMotion();
  if (!on) return null;
  return (
    <div aria-hidden data-fx="sweep" className="absolute inset-0 overflow-hidden">
      <div
        className="fx-sweep absolute inset-y-0 left-0 w-[45%]"
        style={{ background: "linear-gradient(100deg, transparent 38%, rgba(120,220,255,0.07) 50%, transparent 62%)" }}
      />
    </div>
  );
}
