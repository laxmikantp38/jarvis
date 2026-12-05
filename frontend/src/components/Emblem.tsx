/** An original holographic core: concentric rings, a faceted lattice and a lit centre. */
export function Emblem({ busy }: { busy: boolean }) {
  const spokes = Array.from({ length: 12 }, (_, i) => i * 30);
  const corners: [number, number][] = [
    [120, 34],
    [194, 77],
    [194, 163],
    [120, 206],
    [46, 163],
    [46, 77],
  ];
  return (
    <svg viewBox="0 0 240 240" className="h-full w-full" role="img" aria-label="Assistant core">
      <defs>
        <radialGradient id="core" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#e6fbff" />
          <stop offset="35%" stopColor="#00BFFF" />
          <stop offset="100%" stopColor="#00BFFF" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#00BFFF" />
          <stop offset="100%" stopColor="#895CFF" />
        </linearGradient>
      </defs>
      <circle cx="120" cy="120" r="112" fill="none" stroke="#00BFFF" strokeOpacity=".18" />
      <g className="spin-slow">
        <circle cx="120" cy="120" r="102" fill="none" stroke="url(#ring)" strokeWidth="2" strokeDasharray="4 10" />
        {spokes.map((a) => (
          <line key={a} x1="120" y1="12" x2="120" y2="22" stroke="#00BFFF" strokeWidth="2" transform={`rotate(${a} 120 120)`} />
        ))}
      </g>
      <g className="spin-rev">
        <polygon points="120,34 194,77 194,163 120,206 46,163 46,77" fill="none" stroke="url(#ring)" strokeWidth="1.5" />
        <polygon
          points="120,58 173,89 173,151 120,182 67,151 67,89"
          fill="#00BFFF"
          fillOpacity=".05"
          stroke="#00BFFF"
          strokeOpacity=".5"
        />
        {corners.map(([x, y]) => (
          <line key={`${x}-${y}`} x1="120" y1="120" x2={x} y2={y} stroke="#00BFFF" strokeOpacity=".25" />
        ))}
      </g>
      <circle cx="120" cy="120" r="46" fill="url(#core)" className={busy ? "pulse-ring" : ""} />
      <circle cx="120" cy="120" r="14" fill="#f5fdff" />
      <circle cx="120" cy="120" r="24" fill="none" stroke="#f5fdff" strokeOpacity=".6" />
    </svg>
  );
}
