/**
 * The Virtual Office's depth layers. The picture is cut into layers from back to front; every overlay is
 * rendered into the layer it belongs to (through a portal), so it moves with that layer and stays on the
 * art. With no layers set up (tests, or the flat view) everything renders in place as before.
 */
import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";

export const DEPTHS = ["back", "upper", "core", "middle", "floor", "front", "edge", "top"] as const;
export type Depth = (typeof DEPTHS)[number];

/** Each layer's distance from the picture plane, in percent of the scene's width (negative is further away). */
export const DEPTH_Z: Record<Depth, number> = { back: -15, upper: -9, core: -3, middle: 1.5, floor: 4.5, front: 6.5, edge: 11, top: 12 };

/** Where each member's things go: the assistant and the growth officer sit upstairs, then the middle and the front cabins. */
export const MEMBER_DEPTH: Record<string, Depth> = { assistant: "upper", growth: "upper", engineer: "middle", qa: "middle", manager: "front", producer: "front" };

export type LayerNodes = Partial<Record<Depth, HTMLElement | null>>;

const Layers = createContext<LayerNodes | null>(null);
export const LayersProvider = Layers.Provider;

/** Render children into a depth layer; in place when the scene has no layers. */
export function InLayer({ at, children }: { at: Depth; children: ReactNode }) {
  const nodes = useContext(Layers);
  if (!nodes) return <>{children}</>;
  const node = nodes[at];
  return node ? createPortal(children, node) : null;
}
