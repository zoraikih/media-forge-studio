import { AbsoluteFill, Audio, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import {
  GasExpansionScene,
  GasExchangeScene,
  LightAbsorptionScene,
  MagmaCoolingScene,
  OrbitScene,
  RotationScene,
  SedimentLayeringScene,
  SolidLatticeScene,
} from "./SceneVisuals";

export type Scene = {
  id: string;
  kind: string;
  label: string;
  start: number;
  end: number;
  timing_method?: string;
  cues?: string[];
};

export type Caption = { start: number; end: number; text: string };

export type NarrationProps = {
  title: string;
  language: string;
  audioFile: string;
  captions: Caption[];
  scenes: Scene[];
  durationSeconds: number;
  width: number;
  height: number;
  fps: number;
};

const W = 1920;
const H = 1080;

function sky(id: string, top: string, bottom: string) {
  return (
    <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stopColor={top} />
      <stop offset="100%" stopColor={bottom} />
    </linearGradient>
  );
}

function EvaporationScene({ frame }: { frame: number }) {
  const particles = Array.from({ length: 18 }, (_, i) => i);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>
        {sky("sky-ev", "#0B1C33", "#164A63")}
        {sky("sea-ev", "#0E5A7A", "#072638")}
      </defs>
      <rect width={W} height={H} fill="url(#sky-ev)" />
      <circle cx={1500} cy={220} r={110} fill="#FFD166" />
      {Array.from({ length: 12 }, (_, i) => {
        const angle = (i * Math.PI) / 6 + frame * 0.004;
        const x1 = 1500 + Math.cos(angle) * 140;
        const y1 = 220 + Math.sin(angle) * 140;
        const x2 = 1500 + Math.cos(angle) * 215;
        const y2 = 220 + Math.sin(angle) * 215;
        return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#FFE8A3" strokeWidth={7} opacity={0.75} />;
      })}
      <rect y={790} width={W} height={290} fill="url(#sea-ev)" />
      {[0, 1, 2].map((i) => {
        const points = Array.from({ length: 25 }, (_, j) => {
          const x = j * 80;
          const y = 800 + i * 55 + Math.sin(j * 0.5 + frame * 0.06 + i) * 14;
          return `${x},${y}`;
        }).join(" ");
        return <polyline key={i} points={points} fill="none" stroke="#37DCF2" strokeWidth={5} opacity={0.5} />;
      })}
      {particles.map((i) => {
        const x = 260 + ((i * 83) % 1450);
        const rise = (frame * 2.2 + i * 47) % 520;
        const y = 790 - rise;
        return <circle key={i} cx={x} cy={y} r={9} fill="#DCEFFA" opacity={0.32} />;
      })}
    </svg>
  );
}

function CondensationScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>{sky("sky-cond", "#0B1B2E", "#1B3B52")}</defs>
      <rect width={W} height={H} fill="url(#sky-cond)" />
      {Array.from({ length: 16 }, (_, i) => {
        const x = 250 + ((i * 97) % 1400);
        const rise = (frame * 1.8 + i * 53) % 470;
        return <circle key={i} cx={x} cy={760 - rise} r={10} fill="#E8EEFC" opacity={0.3} />;
      })}
      {[0, 1, 2, 3, 4].map((i) => {
        const pulse = 1 + Math.sin(frame * 0.05 + i) * 0.02;
        return (
          <ellipse
            key={i}
            cx={760 + i * 150}
            cy={430 + Math.sin(frame * 0.02 + i) * 12}
            rx={170 * pulse}
            ry={95 * pulse}
            fill="#E8EEFC"
            opacity={0.88}
          />
        );
      })}
      <ellipse cx={1020} cy={500} rx={230} ry={70} fill="#C9D8E8" opacity={0.75} />
    </svg>
  );
}

function PrecipitationScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>{sky("sky-rain", "#0A1526", "#1A2E44")}</defs>
      <rect width={W} height={H} fill="url(#sky-rain)" />
      {[0, 1, 2, 3, 4].map((i) => (
        <ellipse key={i} cx={760 + i * 150} cy={270} rx={175} ry={95} fill="#5B6B7D" opacity={0.92} />
      ))}
      {Array.from({ length: 44 }, (_, i) => {
        const x = 250 + ((i * 79) % 1450);
        const y = 380 + ((frame * 16 + i * 41) % 520);
        return <line key={i} x1={x} y1={y} x2={x} y2={y + 42} stroke="#7DD3FC" strokeWidth={5} opacity={0.65} />;
      })}
      <rect y={890} width={W} height={190} fill="#123A2A" />
      {Array.from({ length: 18 }, (_, i) => {
        const x = 300 + ((i * 97) % 1350);
        const splash = (frame * 2 + i * 29) % 100;
        return <ellipse key={i} cx={x} cy={895} rx={26} ry={7} fill="#9FE8D8" opacity={0.45 - splash / 300} />;
      })}
    </svg>
  );
}

function CollectionScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>
        {sky("sky-coll", "#0B1C33", "#1E5A6E")}
        {sky("sea-coll", "#0E5A7A", "#072638")}
        {sky("river-coll", "#1B6B7A", "#0E4C6B")}
      </defs>
      <rect width={W} height={H} fill="url(#sky-coll)" />
      <path d="M0,760 Q300,650 600,740 T1200,730 T1920,760 L1920,1080 L0,1080 Z" fill="#164A3B" opacity={0.9} />
      <path
        d="M690,740 C630,820 900,880 810,960 C740,1030 940,1050 880,1080 L1120,1080 C1080,1000 900,960 980,880 C1050,820 820,790 780,740 Z"
        fill="url(#river-coll)"
        opacity={0.95}
      />
      <path
        d="M690,740 C630,820 900,880 810,960 C740,1030 940,1050 880,1080"
        fill="none"
        stroke="#37DCF2"
        strokeWidth={7}
        opacity={0.7}
      />
      <rect y={960} width={W} height={120} fill="url(#sea-coll)" />
      {Array.from({ length: 26 }, (_, i) => {
        const x = 250 + ((i * 73) % 1450);
        const y = 380 + ((frame * 13 + i * 37) % 480);
        return <line key={i} x1={x} y1={y} x2={x} y2={y + 36} stroke="#7DD3FC" strokeWidth={4} opacity={0.5} />;
      })}
      {[0, 1, 2, 3].map((i) => {
        const y = 860 + i * 34;
        const x = 800 + Math.sin(frame * 0.05 + i) * 26;
        return (
          <polygon
            key={i}
            points={`${x + 40},${y} ${x},${y - 16} ${x},${y + 16}`}
            fill="#E8EEFC"
            opacity={0.7}
          />
        );
      })}
    </svg>
  );
}

function GenericScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>{sky("sky-gen", "#0B1C33", "#1B6B7A")}</defs>
      <rect width={W} height={H} fill="url(#sky-gen)" />
      {[0, 1, 2].map((i) => {
        const points = Array.from({ length: 30 }, (_, j) => {
          const x = j * 70;
          const y = 760 + i * 60 + Math.sin(j * 0.4 + frame * 0.05 + i) * 22;
          return `${x},${y}`;
        }).join(" ");
        return <polyline key={i} points={points} fill="none" stroke="#37DCF2" strokeWidth={5} opacity={0.4} />;
      })}
      {Array.from({ length: 20 }, (_, i) => (
        <circle key={i} cx={200 + ((i * 89) % 1500)} cy={200 + ((i * 53) % 400)} r={10} fill="#E8EEFC" opacity={0.25} />
      ))}
    </svg>
  );
}

function SceneVisual({ kind, frame }: { kind: string; frame: number }) {
  switch (kind) {
    case "evaporation":
      return <EvaporationScene frame={frame} />;
    case "condensation":
      return <CondensationScene frame={frame} />;
    case "precipitation":
      return <PrecipitationScene frame={frame} />;
    case "collection":
      return <CollectionScene frame={frame} />;
    case "light_absorption":
      return <LightAbsorptionScene frame={frame} />;
    case "gas_exchange":
      return <GasExchangeScene frame={frame} />;
    case "orbit":
      return <OrbitScene frame={frame} />;
    case "rotation":
      return <RotationScene frame={frame} />;
    case "magma_cooling":
      return <MagmaCoolingScene frame={frame} />;
    case "sediment_layering":
      return <SedimentLayeringScene frame={frame} />;
    case "solid_lattice":
      return <SolidLatticeScene frame={frame} />;
    case "gas_expansion":
      return <GasExpansionScene frame={frame} />;
    default:
      return <GenericScene frame={frame} />;
  }
}

export function NarrationVideo({
  title, language, audioFile, captions, scenes, width, height, fps,
}: NarrationProps) {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const seconds = frame / fps;
  const rtl = language.startsWith("ar");
  const fade = 0.4;

  const opacityFor = (scene: Scene) => {
    if (seconds < scene.start - fade || seconds > scene.end + fade) return 0;
    if (seconds < scene.start) return (seconds - (scene.start - fade)) / fade;
    if (seconds > scene.end) return 1 - (seconds - scene.end) / fade;
    return 1;
  };

  const active = scenes.reduce(
    (best, scene) => (opacityFor(scene) > (best ? opacityFor(best) : -1) ? scene : best),
    null as Scene | null,
  );
  const caption = captions.find((item) => seconds >= item.start && seconds <= item.end);
  const captionOpacity = caption
    ? Math.min(
        interpolate(seconds, [caption.start - 0.1, caption.start + 0.1], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
        interpolate(seconds, [caption.end - 0.1, caption.end], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
      )
    : 0;
  const progress = Math.min(1, frame / Math.max(durationInFrames - 1, 1));

  return (
    <AbsoluteFill style={{ backgroundColor: "#0b1220", fontFamily: "DejaVu Sans, sans-serif" }}>
      <Audio src={staticFile(audioFile)} />
      {scenes.map((scene) => {
        const opacity = opacityFor(scene);
        if (opacity <= 0) return null;
        return (
          <AbsoluteFill key={scene.id} style={{ opacity }}>
            <SceneVisual kind={scene.kind} frame={frame} />
          </AbsoluteFill>
        );
      })}

      {active && (
        <div
          dir={rtl ? "rtl" : "ltr"}
          style={{
            position: "absolute",
            top: "4.5%",
            left: "50%",
            transform: "translateX(-50%)",
            background: "rgba(8,16,28,0.7)",
            border: "1px solid rgba(125,211,252,0.35)",
            borderRadius: 999,
            padding: "10px 34px",
            fontSize: Math.round(width * 0.016),
            color: "#F4F8FC",
            opacity: opacityFor(active),
          }}
        >
          {active.label}
        </div>
      )}

      <div
        dir={rtl ? "rtl" : "ltr"}
        style={{
          position: "absolute",
          top: "4.5%",
          right: "3.5%",
          fontSize: Math.round(width * 0.012),
          letterSpacing: 4,
          color: "#7DD3FC",
          opacity: 0.8,
        }}
      >
        {title}
      </div>

      <div
        style={{
          position: "absolute",
          left: "8%",
          right: "8%",
          bottom: "7%",
          display: "flex",
          justifyContent: "center",
          alignItems: "flex-end",
          pointerEvents: "none",
        }}
      >
        {caption && (
          <div
            dir={rtl ? "rtl" : "ltr"}
            style={{
              background: "rgba(8,16,28,0.78)",
              border: "1px solid rgba(125,211,252,0.4)",
              borderRadius: 16,
              padding: "18px 34px",
              maxWidth: "88%",
              fontSize: Math.round(width * 0.022),
              lineHeight: 1.55,
              textAlign: "center",
              color: "#F4F8FC",
              textShadow: "0 2px 8px rgba(0,0,0,0.85)",
              opacity: captionOpacity,
            }}
          >
            {caption.text}
          </div>
        )}
      </div>

      <div
        style={{
          position: "absolute",
          left: 0,
          bottom: 0,
          height: 6,
          width: `${progress * 100}%`,
          background: "#37DCF2",
          opacity: 0.7,
        }}
      />
    </AbsoluteFill>
  );
}
