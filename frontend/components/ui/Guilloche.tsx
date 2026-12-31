// FILE: frontend/components/ui/Guilloche.tsx | ENGRAVED ROSETTE (like the guilloché on Pakistani stamp paper), decorative only
'use client';

import { useMemo } from 'react';

function rosette(ring: number) {
  const cx = 300, cy = 300, R = 250 - ring * 62, petals = 18 + ring * 6, d = 30 + ring * 6, w = 36 + ring * 9;
  let p = '';
  for (let t = 0; t <= Math.PI * 2 + 0.001; t += Math.PI / 360) {
    const rad = R + d * Math.cos(petals * t) + w * Math.sin(3 * t) * 0.25;
    p += (p ? 'L' : 'M') + (cx + rad * Math.cos(t)).toFixed(1) + ' ' + (cy + rad * Math.sin(t)).toFixed(1);
  }
  return p;
}

/** Draws itself in once (stroke animation), still under reduced motion. Colour comes from `color`. */
export default function Guilloche({ rings = 3, color = 'rgba(179,205,189,.55)', className, style }: { rings?: number; color?: string; className?: string; style?: React.CSSProperties }) {
  const paths = useMemo(() => Array.from({ length: rings }, (_, k) => rosette(k)), [rings]);
  return (
    <svg viewBox="0 0 600 600" className={className} style={style} aria-hidden focusable="false">
      <style>{`.g-d{stroke-dasharray:4000;stroke-dashoffset:4000;animation:g-draw 2.8s cubic-bezier(.16,1,.3,1) forwards}@keyframes g-draw{to{stroke-dashoffset:0}}@media (prefers-reduced-motion:reduce){.g-d{animation:none;stroke-dashoffset:0}}`}</style>
      {paths.map((d, k) => [0, 4, 8].map((rot, j) => (
        <path key={`${k}-${j}`} className="g-d" d={d} fill="none" stroke={color} strokeWidth={0.7} transform={`rotate(${rot} 300 300)`} style={{ animationDelay: `${k * 200 + j * 120}ms` }} />
      )))}
    </svg>
  );
}
