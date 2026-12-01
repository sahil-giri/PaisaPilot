import { cn } from "@/lib/cn";

/**
 * Cockpit-style instrument dial for the 0–100 health score.
 * Pure SVG + arithmetic, so it renders on the server with no chart library.
 *
 * Geometry: a 240° sweep that starts bottom-left (150°) and ends bottom-right
 * (390° = 30°). Angles are measured clockwise from the +x axis (SVG space).
 */
const CX = 130;
const CY = 125;
const R = 90;
const START = 150;
const SWEEP = 240;
const TICKS = 50; // one tick per 2 points

const polar = (angle: number, radius: number) => {
  const rad = (angle * Math.PI) / 180;
  return { x: CX + radius * Math.cos(rad), y: CY + radius * Math.sin(rad) };
};

const arc = (from: number, to: number, radius = R) => {
  const a = polar(from, radius);
  const b = polar(to, radius);
  const large = to - from > 180 ? 1 : 0;
  return `M ${a.x.toFixed(2)} ${a.y.toFixed(2)} A ${radius} ${radius} 0 ${large} 1 ${b.x.toFixed(2)} ${b.y.toFixed(2)}`;
};

export function HealthScoreDial({
  score,
  bandLabel,
  className,
}: {
  score: number;
  bandLabel: string;
  className?: string;
}) {
  const clamped = Math.min(100, Math.max(0, score));
  const valueAngle = START + (SWEEP * clamped) / 100;
  const marker = polar(valueAngle, R);

  return (
    <svg
      viewBox="0 0 260 200"
      role="img"
      aria-label={`Financial health score ${clamped} out of 100, ${bandLabel}`}
      className={cn("h-auto w-full max-w-[19rem]", className)}
    >
      {/* ticks */}
      {Array.from({ length: TICKS + 1 }, (_, i) => {
        const angle = START + (SWEEP * i) / TICKS;
        const major = i % 5 === 0;
        const from = polar(angle, R + 14);
        const to = polar(angle, R + (major ? 25 : 20));
        const reached = (i / TICKS) * 100 <= clamped;
        return (
          <line
            key={i}
            x1={from.x}
            y1={from.y}
            x2={to.x}
            y2={to.y}
            strokeWidth={major ? 2 : 1}
            strokeLinecap="round"
            className={reached ? "stroke-pilot-600" : "stroke-line-strong"}
          />
        );
      })}

      {/* track + filled arc */}
      <path d={arc(START, START + SWEEP)} fill="none" strokeWidth={12} strokeLinecap="round" className="stroke-line" />
      {clamped > 0 && (
        <path d={arc(START, valueAngle)} fill="none" strokeWidth={12} strokeLinecap="round" className="stroke-pilot-600" />
      )}

      {/* marker */}
      <circle cx={marker.x} cy={marker.y} r={9} strokeWidth={3} className="fill-marigold-500 stroke-surface" />

      {/* readout */}
      <text
        x={CX}
        y={CY + 14}
        textAnchor="middle"
        className="fill-ink font-display text-[3.75rem] font-bold tabular"
        style={{ fontVariationSettings: '"opsz" 96' }}
      >
        {clamped}
      </text>
      <text x={CX} y={CY + 38} textAnchor="middle" className="fill-muted text-[0.8rem]">
        out of 100
      </text>

      {/* scale ends */}
      <text x={polar(START, R).x} y={192} textAnchor="middle" className="fill-muted text-[0.7rem] tabular">
        0
      </text>
      <text x={polar(START + SWEEP, R).x} y={192} textAnchor="middle" className="fill-muted text-[0.7rem] tabular">
        100
      </text>
    </svg>
  );
}
