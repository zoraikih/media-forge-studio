// Additional scene visuals for the post-review regression corpus (O4 exit
// criterion). Each component animates on the current frame so the delivered
// artifact differs across sampled frames (the frame_variation gate measures
// this). All visuals are 1920x1080 SVG, drawn with the same visual language as
// the water-cycle scenes: dark sky gradient, one accent colour, moving motifs.

const W = 1920;
const H = 1080;

function gradient(id: string, top: string, bottom: string) {
  return (
    <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stopColor={top} />
      <stop offset="100%" stopColor={bottom} />
    </linearGradient>
  );
}

function Sky({ id, top, bottom }: { id: string; top: string; bottom: string }) {
  return (
    <>
      <defs>{gradient(id, top, bottom)}</defs>
      <rect width={W} height={H} fill={`url(#${id})`} />
    </>
  );
}

// --- photosynthesis -------------------------------------------------------

export function LightAbsorptionScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-light" top="#0A1F14" bottom="#14532D" />
      <circle cx={380} cy={250} r={150} fill="#FFD166" />
      {Array.from({ length: 14 }, (_, i) => {
        const angle = (i * Math.PI) / 7 + frame * 0.01;
        return (
          <line
            key={i}
            x1={380 + Math.cos(angle) * 190}
            y1={250 + Math.sin(angle) * 190}
            x2={380 + Math.cos(angle) * 300}
            y2={250 + Math.sin(angle) * 300}
            stroke="#FFE8A3"
            strokeWidth={8}
            opacity={0.7}
          />
        );
      })}
      <path
        d="M960,860 C700,760 760,430 960,360 C1160,430 1220,760 960,860 Z"
        fill="#2E8B57"
        opacity={0.92}
      />
      <path d="M960,860 C930,700 950,520 960,360" stroke="#B7E4C7" strokeWidth={10} fill="none" opacity={0.7} />
      {Array.from({ length: 6 }, (_, i) => (
        <path
          key={i}
          d={`M960,${520 + i * 45} C${860 - i * 10},${500 + i * 45} ${820},${470 + i * 45} 790,${440 + i * 45}`}
          stroke="#B7E4C7"
          strokeWidth={6}
          fill="none"
          opacity={0.55}
        />
      ))}
      {Array.from({ length: 10 }, (_, i) => {
        const travel = (frame * 9 + i * 61) % 560;
        const x = 470 + ((i * 71) % 260) + travel * 0.9;
        const y = 300 + travel * 0.55;
        return <circle key={i} cx={x} cy={y} r={9} fill="#FFF3C4" opacity={0.6} />;
      })}
      {Array.from({ length: 8 }, (_, i) => {
        const rise = (frame * 1.6 + i * 40) % 300;
        return (
          <circle
            key={i}
            cx={1250 + ((i * 53) % 220)}
            cy={900 - rise}
            r={12}
            fill="#DCEFFA"
            opacity={0.35 - rise / 1200}
          />
        );
      })}
    </svg>
  );
}

export function GasExchangeScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-gas" top="#0B1F2E" bottom="#134E4A" />
      <ellipse cx={960} cy={560} rx={330} ry={230} fill="#2E8B57" opacity={0.9} />
      <path d="M760,560 L1160,560" stroke="#B7E4C7" strokeWidth={10} opacity={0.75} />
      {Array.from({ length: 5 }, (_, i) => {
        const x = 220 + i * 60 + ((frame * 11) % 160);
        return (
          <g key={`in-${i}`} opacity={0.75}>
            <circle cx={x} cy={700} r={22} fill="#9FE8D8" />
            <text x={x} y={708} textAnchor="middle" fontSize={20} fill="#06251F" fontFamily="DejaVu Sans">
              CO2
            </text>
          </g>
        );
      })}
      {Array.from({ length: 5 }, (_, i) => {
        const x = 1180 + i * 60 + ((frame * 9) % 140);
        return (
          <g key={`out-${i}`} opacity={0.8}>
            <circle cx={x} cy={430} r={22} fill="#FDE68A" />
            <text x={x} y={438} textAnchor="middle" fontSize={20} fill="#3F2A06" fontFamily="DejaVu Sans">
              O2
            </text>
          </g>
        );
      })}
      <path d="M320,620 C420,600 520,590 700,570" stroke="#9FE8D8" strokeWidth={12} fill="none" opacity={0.8} />
      <path d="M1180,460 C1260,440 1360,420 1560,380" stroke="#FDE68A" strokeWidth={12} fill="none" opacity={0.8} />
      {Array.from({ length: 12 }, (_, i) => (
        <circle
          key={`spore-${i}`}
          cx={300 + ((i * 131) % 1300)}
          cy={150 + ((i * 67) % 220) + Math.sin(frame * 0.03 + i) * 12}
          r={7}
          fill="#DCEFFA"
          opacity={0.35}
        />
      ))}
    </svg>
  );
}

// --- solar system ---------------------------------------------------------

export function OrbitScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-orbit" top="#050B18" bottom="#0F1B33" />
      {Array.from({ length: 40 }, (_, i) => (
        <circle
          key={i}
          cx={200 + ((i * 173) % 1520)}
          cy={120 + ((i * 97) % 800) + Math.sin(frame * 0.02 + i) * 4}
          r={3}
          fill="#FFFFFF"
          opacity={0.5}
        />
      ))}
      <circle cx={960} cy={540} r={170} fill="#FFB703" />
      {Array.from({ length: 18 }, (_, i) => {
        const angle = (i * Math.PI) / 9 + frame * 0.006;
        return (
          <line
            key={i}
            x1={960 + Math.cos(angle) * 200}
            y1={540 + Math.sin(angle) * 200}
            x2={960 + Math.cos(angle) * 245}
            y2={540 + Math.sin(angle) * 245}
            stroke="#FFE8A3"
            strokeWidth={6}
            opacity={0.6}
          />
        );
      })}
      {[300, 430, 580].map((radius, index) => (
        <ellipse
          key={radius}
          cx={960}
          cy={540}
          rx={radius}
          ry={radius * 0.42}
          fill="none"
          stroke="#37DCF2"
          strokeWidth={2}
          opacity={0.35}
        />
      ))}
      {[
        { radius: 300, size: 26, colour: "#93C5FD", speed: 0.012, phase: 0 },
        { radius: 430, size: 38, colour: "#FCA5A5", speed: 0.007, phase: 1.6 },
        { radius: 580, size: 30, colour: "#FDE68A", speed: 0.004, phase: 3.1 },
      ].map((planet) => {
        const angle = planet.phase + frame * planet.speed;
        return (
          <circle
            key={planet.radius}
            cx={960 + Math.cos(angle) * planet.radius}
            cy={540 + Math.sin(angle) * planet.radius * 0.42}
            r={planet.size}
            fill={planet.colour}
          />
        );
      })}
    </svg>
  );
}

export function RotationScene({ frame }: { frame: number }) {
  const spin = frame * 0.02;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-rotation" top="#050B18" bottom="#101C33" />
      <circle cx={960} cy={540} r={240} fill="#1D4ED8" />
      {Array.from({ length: 8 }, (_, i) => {
        const y = 540 - 240 + i * 60;
        return (
          <ellipse
            key={i}
            cx={960}
            cy={y}
            rx={Math.sqrt(Math.max(0, 240 * 240 - (y - 540) * (y - 540)))}
            ry={18}
            fill="none"
            stroke="#93C5FD"
            strokeWidth={6}
            opacity={0.35}
          />
        );
      })}
      {Array.from({ length: 10 }, (_, i) => {
        const angle = spin + (i * Math.PI) / 5;
        return (
          <ellipse
            key={i}
            cx={960 + Math.cos(angle) * 150}
            cy={540 + Math.sin(angle * 0.4) * 40}
            rx={70}
            ry={34}
            fill="#3B82F6"
            opacity={0.55}
          />
        );
      })}
      <line x1={960} y1={230} x2={960} y2={850} stroke="#DCEFFA" strokeWidth={6} opacity={0.5} />
      <line x1={760} y1={540} x2={1160} y2={540} stroke="#DCEFFA" strokeWidth={6} opacity={0.35} />
      <text x={1000} y={250} fontSize={28} fill="#DCEFFA" fontFamily="DejaVu Sans" opacity={0.8}>
        axis
      </text>
      <text x={1600} y={180} fontSize={28} fill="#7DD3FC" fontFamily="DejaVu Sans" opacity={0.8}>
        rotation
      </text>
    </svg>
  );
}

// --- rock cycle -----------------------------------------------------------

export function MagmaCoolingScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <defs>
        {gradient("sky-magma", "#1A0703", "#3B0A05")}
        {gradient("lava", "#F97316", "#7C2D12")}
      </defs>
      <rect width={W} height={H} fill="url(#sky-magma)" />
      <path
        d={`M0,820 C240,${780 + Math.sin(frame * 0.02) * 18} 420,860 640,840 C900,815 1100,880 1320,850 C1520,825 1720,870 1920,840 L1920,1080 L0,1080 Z`}
        fill="url(#lava)"
        opacity={0.9}
      />
      {Array.from({ length: 9 }, (_, i) => {
        const rise = (frame * 1.2 + i * 47) % 200;
        return <circle key={i} cx={220 + ((i * 211) % 1500)} cy={820 - rise} r={14} fill="#FDBA74" opacity={0.5} />;
      })}
      {Array.from({ length: 7 }, (_, i) => {
        const height = 80 + ((i * 37) % 120) + Math.sin(frame * 0.01 + i) * 8;
        const x = 180 + i * 230;
        return (
          <polygon
            key={i}
            points={`${x},700 ${x + 60},${700 - height} ${x + 120},700`}
            fill="#57534E"
            opacity={0.9}
          />
        );
      })}
      {Array.from({ length: 10 }, (_, i) => (
        <circle
          key={`crystal-${i}`}
          cx={160 + ((i * 191) % 1600)}
          cy={720 + ((i * 43) % 60)}
          r={6}
          fill="#E7C6FF"
          opacity={0.6}
        />
      ))}
      <text x={1400} y={200} fontSize={34} fill="#FDBA74" fontFamily="DejaVu Sans" opacity={0.8}>
        1100 C
      </text>
    </svg>
  );
}

export function SedimentLayeringScene({ frame }: { frame: number }) {
  const colours = ["#7C2D12", "#92400E", "#A16207", "#57534E", "#334155"];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-sediment" top="#0B1220" bottom="#1E293B" />
      {colours.map((colour, index) => {
        const base = 240 + index * 150;
        const points = Array.from({ length: 13 }, (_, j) => {
          const x = j * 160;
          const y = base + Math.sin(j * 0.8 + index + frame * 0.01) * 22;
          return `${x},${y}`;
        }).join(" ");
        return (
          <polygon
            key={colour}
            points={`0,1080 1920,1080 ${points} 0,${base + 20}`}
            fill={colour}
            opacity={0.85}
          />
        );
      })}
      {Array.from({ length: 12 }, (_, i) => (
        <ellipse
          key={`grain-${i}`}
          cx={120 + ((i * 233) % 1680)}
          cy={300 + ((i * 97) % 620)}
          rx={16}
          ry={10}
          fill="#E7C6FF"
          opacity={0.4}
        />
      ))}
      <path d="M960,180 L960,1000" stroke="#37DCF2" strokeWidth={5} opacity={0.4} strokeDasharray="14 14" />
      <text x={1000} y={200} fontSize={30} fill="#7DD3FC" fontFamily="DejaVu Sans" opacity={0.8}>
        compaction
      </text>
    </svg>
  );
}

// --- states of matter -----------------------------------------------------

export function SolidLatticeScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-solid" top="#0B1B33" bottom="#1E3A8A" />
      {Array.from({ length: 7 }, (_, row) =>
        Array.from({ length: 11 }, (_, col) => {
          const jitterX = Math.sin(frame * 0.06 + row + col) * 3;
          const jitterY = Math.cos(frame * 0.06 + col) * 3;
          return (
            <g key={`${row}-${col}`}>
              <circle
                cx={320 + col * 128 + jitterX}
                cy={260 + row * 92 + jitterY}
                r={26}
                fill="#93C5FD"
              />
              {col < 10 ? (
                <line
                  x1={320 + col * 128 + jitterX + 26}
                  y1={260 + row * 92 + jitterY}
                  x2={320 + (col + 1) * 128 + jitterX - 26}
                  y2={260 + row * 92 + jitterY}
                  stroke="#BFDBFE"
                  strokeWidth={5}
                  opacity={0.5}
                />
              ) : null}
            </g>
          );
        }),
      )}
      <text x={1500} y={980} fontSize={34} fill="#DCEFFA" fontFamily="DejaVu Sans" opacity={0.8}>
        fixed positions
      </text>
    </svg>
  );
}

export function GasExpansionScene({ frame }: { frame: number }) {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height="100%">
      <Sky id="sky-gas" top="#120A1F" bottom="#4C1D95" />
      {Array.from({ length: 46 }, (_, i) => {
        const angle = i * 0.41;
        const distance = 120 + ((frame * 4 + i * 53) % 720);
        const x = 960 + Math.cos(angle) * distance;
        const y = 540 + Math.sin(angle) * distance * 0.55;
        return <circle key={i} cx={x} cy={y} r={16} fill="#E9D5FF" opacity={0.6} />;
      })}
      <circle cx={960} cy={540} r={150} fill="none" stroke="#C4B5FD" strokeWidth={4} opacity={0.35} strokeDasharray="16 12" />
      <text x={1700} y={1000} fontSize={34} fill="#E9D5FF" fontFamily="DejaVu Sans" opacity={0.85}>
        free motion
      </text>
    </svg>
  );
}
