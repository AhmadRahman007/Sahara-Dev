// FILE: frontend/app/dashboard/voice-test/ModelPicker.tsx | VOICE TEST: WHICH WHISPER MODELS TO RUN
'use client';

import { useSyncExternalStore } from 'react';
import { MODEL_SPEC, webgpuOffered, type WhisperSize } from '@/lib/voice/audio';
import styles from './voicetest.module.css';

export const ALL_SIZES = Object.keys(MODEL_SPEC) as WhisperSize[];
export const DEFAULT_SIZES: WhisperSize[] = ['small', 'large-v3-turbo'];

/** One column of results: a model, with or without the tax-word hint. */
export type Run = { key: string; size: WhisperSize; hint: boolean };
export const runsOf = (sizes: WhisperSize[], withHint: boolean): Run[] => sizes.flatMap((size) => [
  { key: size, size, hint: false },
  ...(withHint ? [{ key: `${size}+hint`, size, hint: true }] : []),
]);

const noop = () => () => {};

export default function ModelPicker({ value, onChange, hint, onHint, disabled }: {
  value: WhisperSize[];
  onChange: (v: WhisperSize[]) => void;
  hint: boolean;
  onHint: (v: boolean) => void;
  disabled?: boolean;
}) {
  // the server render cannot know; the browser answers once mounted
  const gpu = useSyncExternalStore(noop, () => webgpuOffered(), () => true);
  const toggle = (s: WhisperSize) =>
    onChange(value.includes(s) ? value.filter((x) => x !== s) : ALL_SIZES.filter((x) => x === s || value.includes(x)));
  return (
    <fieldset className={styles.picker} disabled={disabled}>
      <legend>Models to run (each must be downloaded first: npm run voice:models -- {value.join(' ') || 'small'})</legend>
      {ALL_SIZES.map((s) => {
        const spec = MODEL_SPEC[s];
        return (
          <label key={s} className={styles.pick}>
            <input type="checkbox" checked={value.includes(s)} onChange={() => toggle(s)} />{' '}
            whisper-{s} <span className={styles.meta}>
              ({spec.device === 'webgpu' ? 'graphics card, WebGPU' : 'CPU'}, about {spec.approxMB >= 1000
                ? `${(spec.approxMB / 1000).toFixed(1)} GB` : `${spec.approxMB} MB`})
              {spec.device === 'webgpu' && !gpu ? ': WebGPU is not offered in this browser' : ''}
            </span>
          </label>
        );
      })}
      <label className={styles.pick}>
        <input type="checkbox" checked={hint} onChange={() => onHint(!hint)} />{' '}
        also run each model with the tax-word hint (zakat, gold, prize bond, wealth statement ...), as extra columns
      </label>
    </fieldset>
  );
}
