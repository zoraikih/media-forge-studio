import { ThreeCanvas } from "@remotion/three";
import { useCurrentFrame, useVideoConfig } from "remotion";
import * as Three from "three";

export function MaterialScene() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 42, position: [3.5, 2.4, 5.5] }}>
      <ambientLight intensity={0.25} />
      <pointLight position={[-4, 4, 3]} intensity={30} color="#37DCF2" />
      <pointLight position={[4, 3, 2]} intensity={25} color="#FF862F" />
      <directionalLight position={[0, 5, 0]} intensity={1.5} />
      <mesh rotation={[frame * 0.02, frame * 0.03, 0]} position={[-1.4, 0.7, 0]}>
        <boxGeometry args={[1.5, 1.5, 1.5]} />
        <meshStandardMaterial color="#5B8DB8" metalness={0.9} roughness={0.15} />
      </mesh>
      <mesh position={[1.3, 0.8, 0]}>
        <sphereGeometry args={[0.95, 48, 48]} />
        <meshStandardMaterial color="#F4F8FC" metalness={0.1} roughness={0.05} />
      </mesh>
      <mesh position={[0, 0.55, -1.4]} rotation={[frame * 0.03, 0, 0]}>
        <torusGeometry args={[0.7, 0.28, 24, 64]} />
        <meshStandardMaterial color="#D4875A" metalness={0.3} roughness={0.55} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.2, 0]}>
        <planeGeometry args={[14, 14]} />
        <meshStandardMaterial color="#162235" metalness={0.1} roughness={0.9} />
      </mesh>
    </ThreeCanvas>
  );
}
