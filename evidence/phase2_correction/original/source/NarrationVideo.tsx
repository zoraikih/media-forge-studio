import { AbsoluteFill, Audio, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

export type NarrationProps = {
  title: string;
  language: string;
  audioFile: string;
  segments: { start: number; end: number; text: string }[];
  durationSeconds: number;
  width: number;
  height: number;
  fps: number;
};

export function NarrationVideo({
  title, language, audioFile, segments, width, height, fps,
}: NarrationProps) {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const seconds = frame / fps;
  const opacity = interpolate(frame, [0, 18], [0, 1], { extrapolateRight: "clamp" });
  const caption = segments.find((segment) => seconds >= segment.start && seconds <= segment.end);
  const rtl = language.startsWith("ar");
  const progress = Math.min(1, frame / Math.max(durationInFrames - 1, 1));

  return (
    <AbsoluteFill
      style={{
        background: "linear-gradient(135deg, #0b1220 0%, #162235 55%, #1b6b7a 100%)",
        fontFamily: "DejaVu Sans, sans-serif",
        color: "#e8eefc",
      }}
    >
      <Audio src={staticFile(audioFile)} />
      <div
        style={{
          position: "absolute",
          inset: 0,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
          padding: width * 0.06,
          gap: height * 0.04,
          opacity,
        }}
      >
        <div style={{ fontSize: Math.round(width * 0.012), letterSpacing: 14, color: "#7dd3fc" }}>
          MEDIA FORGE
        </div>
        <div
          style={{
            fontSize: Math.round(width * 0.045),
            fontWeight: 700,
            textAlign: "center",
            lineHeight: 1.2,
            maxWidth: width * 0.8,
            direction: rtl ? "rtl" : "ltr",
          }}
        >
          {title}
        </div>
        <div
          style={{
            position: "absolute",
            bottom: height * 0.12,
            minHeight: height * 0.12,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "0 64px",
            width: "100%",
          }}
        >
          {caption && (
            <div
              style={{
                background: "rgba(8, 16, 28, 0.72)",
                border: "1px solid rgba(125, 211, 252, 0.4)",
                borderRadius: 14,
                padding: "18px 34px",
                fontSize: Math.round(width * 0.022),
                lineHeight: 1.5,
                textAlign: "center",
                direction: rtl ? "rtl" : "ltr",
                maxWidth: width * 0.82,
                color: "#f4f8fc",
              }}
            >
              {caption.text}
            </div>
          )}
        </div>
      </div>
      <div
        style={{
          position: "absolute",
          left: 0,
          bottom: 0,
          height: 8,
          width: `${progress * 100}%`,
          background: "#37DCF2",
        }}
      />
    </AbsoluteFill>
  );
}
