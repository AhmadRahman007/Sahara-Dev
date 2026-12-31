// FILE: frontend/components/ui/Magnetic.tsx | A LINK OR BUTTON THAT LEANS A LITTLE TOWARDS THE POINTER (desktop mouse only, off under reduced motion)
'use client';

import { useEffect, useRef, type ReactNode } from 'react';

export default function Magnetic({ children, strength = 0.22 }: { children: ReactNode; strength?: number }) {
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || !matchMedia('(hover: hover) and (pointer: fine)').matches || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      const x = (e.clientX - (r.left + r.width / 2)) * strength, y = (e.clientY - (r.top + r.height / 2)) * strength;
      el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    };
    const leave = () => { el.style.transform = ''; };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerleave', leave);
    return () => { el.removeEventListener('pointermove', move); el.removeEventListener('pointerleave', leave); };
  }, [strength]);
  return <span ref={box} style={{ display: 'inline-flex', transition: 'transform 320ms cubic-bezier(.16,1,.3,1)' }}>{children}</span>;
}
