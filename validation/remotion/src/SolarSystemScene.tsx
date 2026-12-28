import { ThreeCanvas } from "@remotion/three";
import { useCurrentFrame, useVideoConfig } from "remotion";
import * as Three from "three";

const PLANETS = [
  { radius: 3.2, speed: 0.045, color: "#37DCF2", size: 0.35 },
  { radius: 4.8, speed: 0.028, color: "#B0B8C0", size: 0.5 },
  { radius: 6.4, speed: 0.017, color: "#7A9BD4", size: 0.7 },
];

export function SolarSystemScene() {
  const frame = useCurrentFrame();
  const { width, height } = useVideoConfig();
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 50, position: [0, 7, 13] }}>
      <ambientLight intensity={0.3} />
      <pointLight position={[0, 0, 0]} intensity={80} />
      <mesh>
        <sphereGeometry args={[1.6, 48, 48]} />
        <meshBasicMaterial color="#FFB84D" />
      </mesh>
      {PLANETS.map((planet, index) => (
        <group key={index} rotation={[0, frame * planet.speed, 0]}>
          <mesh position={[planet.radius, 0, 0]}>
            <sphereGeometry args={[planet.size, 32, 32]} />
            <meshStandardMaterial color={planet.color} metalness={0.2} roughness={0.6} />
          </mesh>
        </group>
      ))}
      <points>
        <bufferGeometry>
          <bufferAttribute
            attach="attributes-position"
            args={[new Float32Array(Array.from({ length: 300 }, (_, i) => Math.sin(i * 12.9898) * 20)), 3]}
          />
        </bufferGeometry>
        <pointsMaterial size={0.08} color="#E8EEFC" />
      </points>
    </ThreeCanvas>
  );
}
