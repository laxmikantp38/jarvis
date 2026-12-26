import { useMotion } from "../../lib/motion";
import { POSE_COLOUR, artOf } from "../../lib/office";
import type { OfficeMember } from "./data";
import { CABIN, PERSON, W, box } from "./geometry";

const FONT = `${(10 / W) * 100}cqw`;
/** The bars of the small screen behind him, as a share of its height. */
const BARS = [38, 52, 44, 66, 58, 82, 74];

/**
 * A cabin built in code, for a member the painted picture has no room for (the growth officer): the same
 * translucent glass, cyan neon edge and desk as the painted cabins, his portrait seated in it, a wall screen
 * and a glow in his live pose colour. Everything is laid in scene pixels like the plates; the hit area and the
 * live plate are drawn by the Picture, so it is picked, dimmed in meetings and beamed to like any other cabin.
 */
export function CodedCabin({ m }: { m: OfficeMember }) {
  const motion = useMotion();
  const cabin = CABIN[m.key];
  const person = PERSON[m.key];
  if (!cabin || !person) return null;
  const tone = POSE_COLOUR[m.pose];
  const busy = m.pose === "working" || m.pose === "thinking" || m.pose === "reviewing";
  const [cx, cy, cw, ch] = cabin;
  // Wall screen: left of him, inside the glass.
  const screen: [number, number, number, number] = [cx + 14, cy + 22, 62, 48];
  const screen2: [number, number, number, number] = [cx + cw - 76, cy + 22, 62, 48];
  return (
    <div aria-hidden data-testid={`coded-cabin-${m.key}`} data-pose={m.pose} className="pointer-events-none absolute inset-0" style={{ fontSize: FONT }}>
      {/* glass: a faint tint, the neon edge and the roof strip */}
      <div
        className="absolute rounded-[1.6em]"
        style={{
          ...box(...cabin),
          background: "linear-gradient(180deg, rgba(110,190,255,0.14) 0%, rgba(20,60,110,0.16) 55%, rgba(8,24,52,0.34) 100%)",
          border: "2px solid rgba(80,190,255,0.85)",
          boxShadow: `0 0 14px rgba(0,160,255,0.7), 0 0 26px ${tone}55, inset 0 0 22px rgba(0,191,255,0.28), inset 0 2px 0 rgba(255,255,255,0.28)`,
        }}
      />
      <div className="absolute rounded-full" style={{ ...box(cx + 22, cy - 3, cw - 44, 5), background: "linear-gradient(90deg, transparent, #19d3ff 20%, #bff4ff 50%, #19d3ff 80%, transparent)", boxShadow: "0 0 12px #19d3ff" }} />
      {/* the room behind him: two wall screens with a rising chart */}
      {[screen, screen2].map((r, k) => (
        <div key={k} className="absolute flex items-end overflow-hidden rounded-[0.5em]" style={{ ...box(...r), background: "rgba(6,22,46,0.92)", border: "1px solid rgba(25,211,255,0.6)", boxShadow: "inset 0 0 8px rgba(0,191,255,0.45)", padding: "0 0.6em", justifyContent: "space-between" }}>
          {BARS.map((v, i) => (
            <span
              key={i}
              className={motion && busy ? "fx-growth-bar block w-[9%] shrink-0 rounded-t-[1px]" : "block w-[9%] shrink-0 rounded-t-[1px]"}
              style={{ height: `${k === 0 ? v : 100 - v * 0.6}%`, background: i % 2 ? "#19d3ff" : "#7ff0ff", opacity: 0.85, animationDelay: `${i * 0.18 + k * 0.4}s` }}
            />
          ))}
        </div>
      ))}
      {/* his desk and chair back */}
      <div className="absolute rounded-t-[1.2em]" style={{ ...box(cx + 40, cy + 92, 170, 56), background: "linear-gradient(180deg, rgba(20,34,58,0.95), rgba(8,16,32,0.95))", border: "1px solid rgba(80,160,220,0.5)" }} />
      {/* the portrait, seated, with a rim of his live colour */}
      <div
        className={`absolute overflow-hidden ${motion && m.pose !== "paused" ? "fx-nod" : ""}`}
        style={{ ...box(...person), borderRadius: "46% 46% 12% 12% / 42% 42% 12% 12%", boxShadow: `0 0 0 2px ${tone}cc, 0 0 16px ${tone}88`, background: "#0b1a30" }}
      >
        <img alt="" draggable={false} src={artOf("team", m.key)} className="h-full w-full object-cover" style={{ objectPosition: "50% 20%", filter: m.pose === "paused" ? "saturate(0.5) brightness(0.8)" : undefined }} />
      </div>
      <div className="absolute rounded-[0.6em]" style={{ ...box(cx + 30, cy + 134, 190, 8), background: "linear-gradient(180deg, #8fa6bd, #3f566e)", boxShadow: `0 0 10px ${tone}66, 0 3px 6px rgba(0,0,0,0.5)` }} />
      {/* floor glow under the cabin */}
      <div className="absolute rounded-full" style={{ ...box(cx + 8, cy + ch - 6, cw - 16, 10), background: `radial-gradient(ellipse, ${tone}88, transparent 70%)` }} />
    </div>
  );
}
