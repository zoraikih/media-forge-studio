import { AbsoluteFill, Audio, interpolate, staticFile, useCurrentFrame } from "remotion";

export function Validation() {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: "clamp" });
  const scale = interpolate(frame, [0, 90], [0.85, 1.02]);

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#0b1220",
        justifyContent: "center",
        alignItems: "center",
        fontFamily: "DejaVu Sans, sans-serif",
      }}
    >
      <Audio src={staticFile("tone.wav")} />
      <div
        style={{
          color: "#e8eefc",
          fontSize: 76,
          fontWeight: 700,
          opacity,
          transform: `scale(${scale})`,
        }}
      >
        MEDIA FORGE
      </div>
      <div style={{ color: "#7dd3fc", fontSize: 34, marginTop: 28, opacity }}>
        Remotion validation render — frame {frame}/90
      </div>
    </AbsoluteFill>
  );
}
