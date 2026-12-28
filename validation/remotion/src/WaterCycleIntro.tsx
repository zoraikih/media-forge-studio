import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { ThreeCanvas } from "@remotion/three";
import * as Three from "three";

function vapor(count: number): Float32Array {
  const data = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) {
    data[i * 3] = (Math.random() - 0.5) * 14;
    data[i * 3 + 1] = Math.random() * 5;
    data[i * 3 + 2] = (Math.random() - 0.5) * 4 - 2;
  }
  return data;
}

export function WaterCycleIntro() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  const opacity = interpolate(frame, [0, 18], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ backgroundColor: "#0b1220", fontFamily: "DejaVu Sans, sans-serif" }}>
      <ThreeCanvas width={width} height={height} camera={{ fov: 50, position: [0, 4, 12] }}>
        <ambientLight intensity={0.4} />
        <pointLight position={[6, 8, 4]} intensity={60} color="#FFD166" />
        <directionalLight position={[0, 5, 2]} intensity={1.2} />
        <mesh position={[4.5, 4, -2]}>
          <sphereGeometry args={[1.4, 48, 48]} />
          <meshBasicMaterial color="#FFD166" />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -2, 0]}>
          <planeGeometry args={[24, 14]} />
          <meshStandardMaterial color="#0E5A7A" metalness={0.2} roughness={0.55} />
        </mesh>
        <points rotation={[0, frame * 0.002, 0]}>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[vapor(300), 3]} />
          </bufferGeometry>
          <pointsMaterial size={0.09} color="#DCEFFA" transparent opacity={0.5} />
        </points>
      </ThreeCanvas>
      <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center", paddingBottom: height * 0.09 }}>
        <div dir="rtl" style={{ color: "#F4F8FC", fontSize: Math.round(width * 0.04), fontWeight: 700, opacity }}>
          دورة الماء
        </div>
        <div dir="rtl" style={{ color: "#7DD3FC", fontSize: Math.round(width * 0.018), opacity, marginTop: 8 }}>
          فيديو تعليمي
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
