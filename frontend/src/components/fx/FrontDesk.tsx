import type { CSSProperties, ReactNode } from "react";
import { POSES, at } from "../../pages/office/seats";
import type { Pose } from "../../pages/office/seats";
import { Eyelids, artUrl } from "./Figure";
import { Speaking } from "./Mouth";
import type { MouthSpec } from "./Mouth";

/** Her mouth in the picture where she talks, on the design itself. */
const MOUTH: MouthSpec = { lips: [[1150, 609.2], [1157.5, 609.6], [1165, 609.5], [1172.5, 608.2], [1179, 607.4]], chin: 643, drop: 5.5, cheek: 4, shift: 1 };
const PEOPLE = ["assistant", "owner"] as const;

/**
 * The two at the Windows front desk: they face the room, and turn to each other for as long as they talk. Every
 * pose is a picture of its own; the new one comes in before the old one goes. They breathe, she blinks and her
 * mouth follows the voice; his face stays as it is.
 */
export function FrontDesk({ pose, children }: { pose: Pose; children?: ReactNode }) {
  return (
    <div aria-hidden data-testid="front-desk" data-pose={pose} className="pointer-events-none absolute inset-0">
      {(Object.keys(POSES) as Pose[]).map((name) => {
        const spec = POSES[name];
        const on = name === pose;
        return (
          <div key={name} data-on={on} className="office-pose absolute inset-0">
            <img alt="" draggable={false} src={artUrl("windows", `${name}-desk`)} className="absolute max-w-none" style={at(spec.desk)} />
            {children}
            {PEOPLE.map((key) => {
              const { body, seat } = spec[key];
              const her = key === "assistant";
              const picture = artUrl("windows", `${name}-${key}`);
              const pivot = { transformOrigin: `${seat[0] - body[0]}px ${seat[1] - body[1]}px` };
              return (
                <div key={key} data-figure-of={on ? key : undefined} data-mood={her && on && name === "answer" ? "talking" : "relaxed"} className="life absolute inset-0"
                  style={{ "--late": her ? "-3.7s" : "0s", "--breath": her ? "3.9s" : "4.4s", "--blink": "5.1s" } as CSSProperties}>
                  <div className={her ? "life-near absolute" : "absolute"} style={{ ...at(body), ...pivot }}>
                    <div className="life-breathe absolute inset-0" style={pivot}>
                      <img alt="" draggable={false} src={picture} className="absolute inset-0 h-full w-full" />
                      {her && on && name === "answer" && <Speaking picture={picture} size={[body[2], body[3]]} spec={{ ...MOUTH, chin: MOUTH.chin - body[1], lips: MOUTH.lips.map(([x, y]) => [x - body[0], y - body[1]]) }} />}
                      {her && <Eyelids eyes={spec.eyes} body={body} slant={spec.slant} />}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
