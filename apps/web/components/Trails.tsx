"use client";

import { useEffect, useRef } from "react";

/**
 * The hero scene: many routes, one origin. Light runs along the routes towards the visitor.
 * Scrolling flies back up them, against the light, until only the route that caused the alert
 * is lit: amber at its origin, coral where the alert went off.
 *
 * Plain WebGL2, no library. Decorative: without WebGL the page keeps its background, and with
 * reduced motion one still frame is drawn.
 */
const STEPS = 90;

const PATH = `
  uniform float uCam; uniform vec2 uAspect; uniform vec2 uLook;
  const float LEN = 60.0;
  // The whole bundle winds; the camera rides on it, so nearby road stays centred.
  vec2 bend(float z) { return vec2(sin(z * 0.085) * 2.6, cos(z * 0.06) * 1.3); }
  vec4 project(vec3 p) {
    vec2 shift = p.xy - bend(uCam) - uLook * (0.4 + (p.z - uCam) * 0.03);
    float d = p.z - uCam;
    return vec4(shift * 1.55 / uAspect, 0.0, d);
  }`;

const TRAIL_VS = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 aAt;      // along 0..1, side -1..1
  layout(location=1) in vec4 aSeed;    // angle, radius, speed, phase
  layout(location=2) in float aCause;
  uniform vec2 uRes; uniform float uWide;
  out float vAlong; out float vSide; out float vDepth; flat out vec4 vSeed; flat out float vCause;
  ${PATH}
  vec3 route(float t) {
    float z = uCam + 0.35 + t * t * (LEN - uCam);
    float open = smoothstep(LEN, LEN - 34.0, z);          // every route closes on the origin
    float a = aSeed.x + sin(z * 0.05 + aSeed.w * 6.28) * 0.35;
    float r = aSeed.y * open;
    return vec3(bend(z) + vec2(cos(a) * r * 1.5, sin(a) * r), z);
  }
  void main() {
    vec3 here = route(aAt.x);
    vec4 a = project(here), b = project(route(min(aAt.x + 0.012, 1.0) + 0.0001));
    vec2 dir = (b.xy / b.w - a.xy / a.w) * uRes;
    vec2 normal = normalize(vec2(-dir.y, dir.x) + 1e-5);
    float px = uWide * clamp(5.0 / a.w, 0.35, 3.2) * (1.0 + aCause * 0.8);
    a.xy += normal * aAt.y * px / uRes * a.w * 2.0;
    gl_Position = a;
    vAlong = here.z; vSide = aAt.y; vDepth = a.w; vSeed = aSeed; vCause = aCause;
  }`;

const TRAIL_FS = `#version 300 es
  precision highp float;
  in float vAlong; in float vSide; in float vDepth; flat in vec4 vSeed; flat in float vCause;
  uniform float uFlow; uniform float uGo; uniform float uGain; uniform float uIn;
  out vec4 color;
  void main() {
    float x = fract(vAlong / (13.0 + vSeed.w * 14.0) + uFlow * vSeed.z + vSeed.w * 7.0);
    float comet = pow(1.0 - x, 7.0) + smoothstep(0.985, 1.0, x);
    float edge = exp(-vSide * vSide * 4.5);
    float fog = exp(-vDepth * 0.045) * smoothstep(0.0, 2.2, vDepth);
    vec3 cool = mix(vec3(0.33, 0.24, 0.95), vec3(0.72, 0.66, 1.0), vSeed.w);
    vec3 route = mix(vec3(1.0, 0.42, 0.34), vec3(1.0, 0.68, 0.24), smoothstep(6.0, 34.0, vAlong));
    vec3 tint = mix(cool, route, vCause);
    float others = mix(1.0, 0.16, uGo);
    float light = mix((0.09 + comet * 1.5) * others, 0.6 + comet * 1.6 + uGo * 0.5, vCause);
    // The light arrives from the origin when the page opens.
    light *= smoothstep(0.0, 9.0, vAlong - 60.0 * (1.0 - uIn));
    vec3 c = tint * light * edge * fog * uGain;
    color = vec4(c, max(c.r, max(c.g, c.b)));
  }`;

const GLOW_VS = `#version 300 es
  precision highp float;
  uniform float uGlow; ${PATH}
  void main() {
    vec4 p = project(vec3(bend(LEN), LEN));
    gl_Position = p; gl_PointSize = uGlow;
  }`;

const GLOW_FS = `#version 300 es
  precision highp float;
  uniform float uIn; uniform float uGo; out vec4 color;
  void main() {
    float d = length(gl_PointCoord - 0.5) * 2.0;
    float g = (exp(-d * d * 9.0) * 0.55 + exp(-d * d * 160.0)) * (1.0 - smoothstep(0.8, 1.0, d));
    vec3 c = vec3(1.0, 0.66, 0.23) * g * uIn * (0.35 + uGo * 0.65);
    color = vec4(c, max(c.r, c.g));
  }`;

function program(gl: WebGL2RenderingContext, vs: string, fs: string) {
  const made = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(made, shader);
  }
  gl.linkProgram(made);
  if (!gl.getProgramParameter(made, gl.LINK_STATUS)) return null;
  const at = (name: string) => gl.getUniformLocation(made, name);
  return { made, at };
}

export function Trails() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current!;
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: false, powerPreference: "low-power" });
    if (!gl) return;
    const trail = program(gl, TRAIL_VS, TRAIL_FS);
    const glow = program(gl, GLOW_VS, GLOW_FS);
    if (!trail || !glow) return;

    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const count = innerWidth < 700 ? 60 : 130;

    const strip = new Float32Array((STEPS + 1) * 4);
    for (let i = 0; i <= STEPS; i++) strip.set([i / STEPS, -1, i / STEPS, 1], i * 4);
    // Even spacing by the golden angle, so every visit gets the same, well-spread roads.
    const seeds = new Float32Array(count * 5);
    for (let i = 0; i < count; i++) {
      const cause = i === 0;
      const noise = (i * 0.7548776662) % 1;
      seeds.set([cause ? -0.62 : i * 2.399963, cause ? 1.5 : 1.7 + noise * 3.6, cause ? 0.24 : 0.12 + noise * 0.22, (i * 0.5698402909) % 1, cause ? 1 : 0], i * 5);
    }

    const roads = gl.createVertexArray();
    gl.bindVertexArray(roads);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, strip, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, seeds, gl.STATIC_DRAW);
    for (const [slot, size, offset] of [[1, 4, 0], [2, 1, 16]] as const) {
      gl.enableVertexAttribArray(slot);
      gl.vertexAttribPointer(slot, size, gl.FLOAT, false, 20, offset);
      gl.vertexAttribDivisor(slot, 1);
    }
    const point = gl.createVertexArray();
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    const look = { x: 0, y: 0, toX: 0, toY: 0 };
    let [frame, visible, last, flow, go, arrive] = [0, true, 0, 0, 0, still ? 1 : 0];

    // The flight, 0 to 1. It arrives 55% through the pinned hero, before the statement (landing.css).
    const target = () => {
      const box = canvas.parentElement!.parentElement!.getBoundingClientRect();
      return Math.min(1, Math.max(0, -box.top / Math.max(1, (box.height - innerHeight) * 0.55)));
    };

    const draw = (now: number) => {
      frame = 0;
      const dt = Math.min(0.05, (now - last) / 1000 || 0.016);
      last = now;
      const before = go;
      go = still ? 0 : go + (target() - go) * (1 - Math.exp(-dt * 14));
      arrive = Math.min(1, arrive + dt / 1.8);
      // Light runs towards the visitor at rest, and back to the origin while they scroll down.
      flow += dt - (go - before) * 9;
      look.x += (look.toX - look.x) * (1 - Math.exp(-dt * 4));
      look.y += (look.toY - look.y) * (1 - Math.exp(-dt * 4));

      const [w, h] = [canvas.width, canvas.height];
      const aspect: [number, number] = w > h ? [w / h, 1] : [1, h / w];
      const eased = 1 - (1 - arrive) ** 3;
      gl.viewport(0, 0, w, h);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      const shared = (use: NonNullable<typeof trail>) => {
        gl.useProgram(use.made);
        gl.uniform1f(use.at("uCam"), go * go * (3 - 2 * go) * 46);
        gl.uniform2f(use.at("uAspect"), ...aspect);
        gl.uniform2f(use.at("uLook"), look.x, look.y);
        gl.uniform1f(use.at("uIn"), eased);
        gl.uniform1f(use.at("uGo"), go);
      };
      const scale = Math.max(Math.min(w, h), 700) / 900;
      shared(trail);
      gl.uniform2f(trail.at("uRes"), w, h);
      gl.uniform1f(trail.at("uFlow"), flow);
      gl.bindVertexArray(roads);
      // A wide faint pass under a thin bright one reads as glow.
      for (const [wide, gain] of [[30 * scale, 0.2], [4 * scale, 1.2]]) {
        gl.uniform1f(trail.at("uWide"), wide);
        gl.uniform1f(trail.at("uGain"), gain);
        gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, (STEPS + 1) * 2, count);
      }
      shared(glow);
      gl.uniform1f(glow.at("uGlow"), Math.min(1000, (170 + go * go * 700) * scale));
      gl.bindVertexArray(point);
      gl.drawArrays(gl.POINTS, 0, 1);
      if (!still) wake();
    };
    const wake = () => {
      if (visible && !document.hidden) frame ||= requestAnimationFrame(draw);
    };

    const resize = new ResizeObserver(() => {
      const ratio = Math.min(devicePixelRatio, innerWidth < 700 ? 1.5 : 1.75);
      canvas.width = Math.max(1, Math.round(canvas.clientWidth * ratio));
      canvas.height = Math.max(1, Math.round(canvas.clientHeight * ratio));
      wake();
    });
    const onScreen = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      wake();
    });
    const onPointer = (event: PointerEvent) => {
      look.toX = event.clientX / innerWidth - 0.5;
      look.toY = 0.5 - event.clientY / innerHeight;
    };
    const onLost = () => cancelAnimationFrame(frame);
    resize.observe(canvas);
    onScreen.observe(canvas);
    canvas.addEventListener("webglcontextlost", onLost);
    document.addEventListener("visibilitychange", wake);
    if (!still && matchMedia("(pointer: fine)").matches) addEventListener("pointermove", onPointer, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      visible = false;
      resize.disconnect();
      onScreen.disconnect();
      canvas.removeEventListener("webglcontextlost", onLost);
      document.removeEventListener("visibilitychange", wake);
      removeEventListener("pointermove", onPointer);
    };
  }, []);

  return <canvas ref={ref} className="trails" aria-hidden="true" />;
}
