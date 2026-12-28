import { ThreeCanvas } from "@remotion/three";
import { useCurrentFrame, useVideoConfig } from "remotion";
import * as Three from "three";

function particleCloud(count: number, spread: number): Float32Array {
  const data = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) {
    const radius = spread * (0.4 + 0.6 * Math.abs(Math.sin(i * 0.37)));
    const theta = i * 0.618 * Math.PI * 2;
    data[i * 3] = Math.cos(theta) * radius;
    data[i * 3 + 1] = Math.sin(i * 0.21) * 2.5;
    data[i * 3 + 2] = Math.sin(theta) * radius;
  }
  return data;
}

export function ParticlesScene() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 55, position: [0, 0, 8] }}>
      <ambientLight intensity={0.4} />
      <pointLight position={[0, 3, 4]} intensity={30} color="#37DCF2" />
      <pointLight position={[-3, -2, 2]} intensity={20} color="#7A9BD4" />
      <mesh rotation={[frame * 0.01, frame * 0.02, 0]}>
        <icosahedronGeometry args={[1.2, 1]} />
        <meshStandardMaterial color="#5B8DB8" metalness={0.6} roughness={0.25} wireframe />
      </mesh>
      <points rotation={[0, frame * 0.004, 0]}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[particleCloud(1200, 4.5), 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.06} color="#B0B8C0" transparent opacity={0.8} />
      </points>
      <points rotation={[0, -frame * 0.006, 0]}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[particleCloud(600, 6.5), 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.04} color="#7dd3fc" transparent opacity={0.6} />
      </points>
    </ThreeCanvas>
  );
}
