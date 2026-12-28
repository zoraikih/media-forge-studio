import { AbsoluteFill, OffthreadVideo, interpolate, staticFile, useCurrentFrame } from "remotion";

export function ThreeShowcase() {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ backgroundColor: "#0b1220" }}>
      <OffthreadVideo src={staticFile("three_scene.mp4")} style={{ width: "100%", height: "100%" }} />
      <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "flex-start", padding: 64 }}>
        <div style={{ color: "#e8eefc", fontSize: 54, fontWeight: 700, opacity }}>
          Three.js scene in a Remotion composition
        </div>
        <div style={{ color: "#7dd3fc", fontSize: 28, opacity, marginTop: 12 }}>
          Rendered headless, composited with OffthreadVideo
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
