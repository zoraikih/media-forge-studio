import { ThreeCanvas } from "@remotion/three";
import { useCurrentFrame, useVideoConfig } from "remotion";
import * as Three from "three";

export function ThreeScene() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 45, position: [0, 0, 5] }}>
      <ambientLight intensity={0.5} />
      <pointLight position={[6, 6, 6]} intensity={40} />
      <directionalLight position={[-4, 3, 2]} intensity={1.2} />
      <mesh rotation={[frame * 0.02, frame * 0.04, 0]}>
        <torusKnotGeometry args={[1, 0.32, 140, 24]} />
        <meshStandardMaterial color="#37DCF2" metalness={0.35} roughness={0.25} />
      </mesh>
      <mesh position={[0, -1.8, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[12, 12]} />
        <meshStandardMaterial color="#162235" />
      </mesh>
    </ThreeCanvas>
  );
}
