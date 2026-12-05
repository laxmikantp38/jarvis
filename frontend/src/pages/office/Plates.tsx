import { W, box } from "./geometry";

/**
 * The cabin name plates. Their wording is painted into the scene art, so each painted title is
 * covered by live text in the same dark-glass style: the member's name, then their role. The icon
 * beside it stays as painted.
 * Rectangles are scene pixels, measured on the 2x art.
 */
type Plate = { key: string; x: number; y: number; w: number; h: number; name: string; title: string; size: number };

export const PLATES: Plate[] = [
  { key: "engineer", x: 171, y: 246, w: 150, h: 47, name: "Dev Malhotra", title: "Chief Technical Officer", size: 10.6 },
  { key: "qa", x: 861, y: 248, w: 140, h: 38, name: "Ananya Iyer", title: "QA Manager", size: 13.5 },
  { key: "manager", x: 173, y: 479, w: 190, h: 38, name: "Meera Kapoor", title: "Social Media & Content Manager", size: 10.2 },
  { key: "producer", x: 832, y: 481, w: 183, h: 39, name: "Zoya Mirza", title: "Video Editor / UGC Video Editor", size: 9.9 },
];

export function Plates() {
  return (
    <>
      {PLATES.map((p) => (
        <div
          key={p.key}
          aria-hidden
          data-testid={`plate-${p.key}`}
          className="pointer-events-none absolute flex flex-col justify-center overflow-hidden font-sans text-white"
          style={{
            ...box(p.x, p.y, p.w, p.h),
            background: "linear-gradient(180deg, #0a1a33 0%, #07132a 100%)",
            fontSize: `${(p.size / W) * 100}cqw`,
          }}
        >
          <span className="whitespace-nowrap font-bold leading-[1.2] tracking-[-0.01em]">{p.name}</span>
          <span className="whitespace-nowrap leading-[1.25] text-white/90" style={{ fontSize: "0.78em" }}>{p.title}</span>
        </div>
      ))}
    </>
  );
}
