import { useEffect, useRef } from "react";
import { onFrame, useMotion } from "../../lib/motion";
import { beatOf } from "../../lib/pace";
import { isResting, onRest } from "../../lib/rest";
import { bgRateOf, easeTo } from "../../lib/stateMap";
import { useAnyEmployeeWorking, useCoreState } from "../../lib/core";
import { at } from "../../pages/office/seats";
import type { Rect } from "../../pages/office/seats";
import { artUrl } from "./Figure";

/**
 * The commander on the Windows wall, alive: the painted locks wave, light runs out along them, and circuits
 * with glowing nodes grow from their ends; the third eye glows, power climbs the trident, the rings turn, the
 * snake sways, the sound bars move and zeros and ones drift up. The graphics card does it from two pictures: the room
 * itself and a map of the hair (scripts/office_jata.py). Without WebGL the painted hair simply stays still.
 */
const REGION: Rect = [734, 88, 666, 444];

const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }";
const FRAGMENT = `
precision highp float;
uniform sampler2D room, map; uniform vec2 size; uniform vec4 region; uniform float clock;
const vec2 HEAD = vec2(360., 145.), EYE = vec2(364., 136.), SNAKE = vec2(503., 279.);
float runs(float far, float turn, float gap, float tail) { float t = fract(far / gap - clock * .55 + turn); return smoothstep(1. - tail, 1., t) * smoothstep(1., .985, t); }
float dice(vec2 at) { return fract(sin(dot(at, vec2(12.9898, 78.233))) * 43758.5453); }
float near(float a, float b, float wide) { return exp(-(a - b) * (a - b) / (wide * wide)); }
// A light going round an ellipse, with a tail behind it.
float turning(vec2 away, float squash, float speed) { float t = fract(atan(away.y * squash, away.x) / 6.2832 - clock * speed); return pow(t, 5.) + pow(fract(t + .5), 5.); }
// Zeros and ones, drifting up.
float digits(vec2 px) {
  vec2 cell = vec2(px.x / 19., px.y / 25. + clock * (.45 + dice(vec2(floor(px.x / 19.), 1.)) * .7));
  vec2 id = floor(cell), inside = (fract(cell) - .5) * vec2(19., 25.);
  float pick = dice(id);
  if (pick > .17) return 0.;
  float one = step(abs(inside.x), .9) * step(abs(inside.y), 4.5);
  float zero = smoothstep(1.3, .5, abs(length(inside * vec2(1.35, 1.)) - 4.));
  return mix(zero, one, step(.085, pick)) * (.45 + .55 * sin(clock * 3. + pick * 90.));
}
void main() {
  vec2 px = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) / size * region.zw;
  float far = distance(px, HEAD);
  float loose = texture2D(map, px / region.zw).r * smoothstep(60., 250., far) * smoothstep(25., 85., abs(px.x - HEAD.x));
  vec2 wave = vec2(sin(px.y * .021 + clock * .9) * 5., sin(px.x * .024 - sign(px.x - HEAD.x) * clock * 1.35) * 11. + sin(px.x * .055 + clock * 2.1) * 2.);
  vec2 from = px + wave * loose;
  // The snake sways from its foot; the sound bars rise and fall.
  float snake = exp(-dot((px - SNAKE) / vec2(62., 74.), (px - SNAKE) / vec2(62., 74.)) * 1.2);
  from.x += sin(clock * 1.1) * 9. * snake * smoothstep(340., 220., px.y);
  float bars = step(abs(px.y - 408.), 21.) * max(step(abs(px.x - 178.), 48.), step(abs(px.x - 532.), 44.));
  if (bars > .5) from.y = 408. + clamp((px.y - 408.) / (.35 + .65 * abs(sin(clock * 2.6 + floor(px.x / 7.) * 1.9))), -20., 20.);
  vec3 known = texture2D(map, from / region.zw).rgb;
  vec3 paint = texture2D(room, (region.xy + from) / vec2(2048., 1152.)).rgb;
  float bright = smoothstep(.3, .95, max(paint.g, paint.b * .8));
  vec2 away = from - HEAD;
  float light = bright * known.r * pow(.5 + .5 * sin(6.2832 * (far / 190. - clock * .45) + sin(atan(away.y, away.x) * 9.) * 2.2), 3.);
  float line = known.b;
  vec3 colour = paint + vec3(.35, .85, 1.) * light * 1.05;
  colour = mix(colour, vec3(.12, .78, 1.), line * .78) + vec3(.8, 1., 1.) * line * runs(far, known.g * 3., 120., .5);
  float seen = max(max(smoothstep(0., .25, known.r), line), max(bars, smoothstep(.02, .2, snake)));
  vec2 eye = px - EYE;
  float beat = .55 + .45 * sin(clock * 2.4);
  float iris = exp(-dot(eye * vec2(1.5, .75), eye * vec2(1.5, .75)) / 60.);
  colour = mix(colour, vec3(1., .5 + .3 * beat, .08 + .3 * beat), min(1., iris * 1.4));
  seen = max(seen, min(1., iris * 1.4));
  // Light laid over the picture.
  vec3 over = vec3(0.);
  float still = 1. - known.r;
  float trident = near(px.x, 137., 46.) * step(px.y, 362.) * step(80., px.y) * still;
  over += vec3(.55, .9, 1.) * bright * trident * (near(fract(px.y / 330. + clock * .38), .5, .11) * 1.1 + .15 * sin(clock * 3.));
  over += vec3(.4, .85, 1.) * bright * still * smoothstep(150., 60., px.y) * smoothstep(70., 130., abs(px.x - 357.)) * turning(px - vec2(345., 42.), 2.6, .16);
  over += vec3(.5, .95, 1.) * bright * smoothstep(375., 400., px.y) * (1. - bars) * turning(px - vec2(354., 408.), 6., -.2);
  float scan = near(px.y, fract(clock * .11) * 620. - 90., 13.);
  over += vec3(.2, .7, 1.) * scan * (.1 + bright * .5) * smoothstep(330., 230., abs(px.x - 354.));
  float ring = near(fract(far / 210. - clock * .2), .5, .035) * smoothstep(330., 90., far) * smoothstep(95., 140., far);
  over += vec3(.1, .5, .9) * ring * .38;
  over += vec3(1., .5, .1) * (exp(-dot(eye, eye) / 1100.) * beat * .5 * (1. - iris) + near(eye.y, 0., 1.6) * near(eye.x, 0., 70.) * beat * .5);
  float edge = smoothstep(0., 40., px.x) * smoothstep(0., 40., region.z - px.x) * smoothstep(0., 30., px.y) * smoothstep(0., 40., region.w - px.y);
  over += vec3(.25, .85, 1.) * digits(px) * (1. - bright) * smoothstep(105., 175., distance(px * vec2(1., .75), HEAD * vec2(1., .9))) * smoothstep(390., 330., px.y) * .75;
  gl_FragColor = vec4(min(colour, 1.) * seen + over * edge, seen);
}`;

function program(gl: WebGLRenderingContext): WebGLProgram | null {
  const made = gl.createProgram();
  if (!made) return null;
  for (const [kind, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(kind);
    if (!shader) return null;
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(made, shader);
  }
  gl.linkProgram(made);
  return gl.getProgramParameter(made, gl.LINK_STATUS) ? made : null;
}

const picture = (src: string) => new Promise<HTMLImageElement>((done, failed) => {
  const img = new Image();
  img.onload = () => done(img);
  img.onerror = failed;
  img.src = src;
});

export function Jata() {
  return useMotion() ? <Locks /> : null;
}

function Locks() {
  const ref = useRef<HTMLCanvasElement>(null);
  const live = useRef({ core: useCoreState(), working: useAnyEmployeeWorking() });
  live.current = { core: useCoreState(), working: useAnyEmployeeWorking() };
  useEffect(() => {
    const gl = ref.current?.getContext("webgl", { alpha: true, antialias: false, depth: false, powerPreference: "low-power" });
    const made = gl ? program(gl) : null;
    if (!gl || !made) return;
    let gone = false;
    let off: (() => void) | undefined;
    let unrest: (() => void) | undefined;
    const textures: WebGLTexture[] = [];
    const corners = gl.createBuffer();
    void Promise.all([picture(artUrl("windows", "scene")), picture(artUrl("windows", "jata"))]).then((pictures) => {
      if (gone) return;
      gl.useProgram(made);
      gl.bindBuffer(gl.ARRAY_BUFFER, corners);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      const p = gl.getAttribLocation(made, "p");
      gl.enableVertexAttribArray(p);
      gl.vertexAttribPointer(p, 2, gl.FLOAT, false, 0, 0);
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      pictures.forEach((img, i) => {
        const texture = gl.createTexture();
        if (texture) textures.push(texture);
        gl.activeTexture(gl.TEXTURE0 + i);
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, img);
        for (const [key, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR]]) gl.texParameteri(gl.TEXTURE_2D, key, value);
        gl.uniform1i(gl.getUniformLocation(made, i ? "map" : "room"), i);
      });
      gl.uniform2f(gl.getUniformLocation(made, "size"), gl.drawingBufferWidth, gl.drawingBufferHeight);
      gl.uniform4f(gl.getUniformLocation(made, "region"), ...REGION);
      const time = gl.getUniformLocation(made, "clock");
      let clock = 0;
      let rate = 0.9;
      let last = 0;
      const draw = (now: number) => {
        if (beatOf(now) === beatOf(last)) return;
        const dt = last ? Math.min(100, now - last) : 16;
        last = now;
        rate = easeTo(rate, Math.max(0.9, bgRateOf(live.current.core, live.current.working)), dt);
        clock += (dt / 1000) * rate;
        gl.uniform1f(time, clock);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      };
      const run = () => {
        if (isResting()) {
          off?.();
          off = undefined;
        } else off ??= onFrame(draw);
      };
      run();
      unrest = onRest(run);
    }).catch(() => undefined); // a picture is missing: the painted hair stays as it is
    return () => {
      gone = true;
      unrest?.();
      off?.();
      textures.forEach((t) => gl.deleteTexture(t));
      gl.deleteBuffer(corners);
      gl.deleteProgram(made);
    };
  }, []);
  return <canvas ref={ref} aria-hidden data-fx="jata" width={REGION[2]} height={REGION[3]} className="pointer-events-none absolute" style={at(REGION)} />;
}
