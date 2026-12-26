import { useState } from "react";
import type { MouseEvent } from "react";

/** A product picture that zooms in under the pointer while hovered. */
export function ZoomImage({ src, alt, className = "" }: { src: string; alt: string; className?: string }) {
  const [origin, setOrigin] = useState("50% 50%");
  const follow = (e: MouseEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - box.left) / box.width) * 100;
    const y = ((e.clientY - box.top) / box.height) * 100;
    setOrigin(`${x}% ${y}%`);
  };
  return (
    <div className={`group overflow-hidden rounded-lg bg-white/5 ${className}`} onMouseMove={follow} onMouseLeave={() => setOrigin("50% 50%")}>
      <img
        src={src}
        alt={alt}
        loading="lazy"
        style={{ transformOrigin: origin }}
        className="h-full w-full object-cover transition-transform duration-200 ease-out group-hover:scale-[2.2]"
      />
    </div>
  );
}
