// FILE: frontend/lib/voice/recorder.ts | VOICE INPUT: RECORD FROM THE MICROPHONE TO 16 kHz MONO (browser only)
// The recording stays in memory in this tab; it is never uploaded or stored. The microphone is released on stop.

import { MAX_SECONDS, SAMPLE_RATE, VoiceErrorKind, micErrorKind, pickMimeType, toMono } from './audio';

export class RecorderError extends Error {
  constructor(public kind: VoiceErrorKind, message: string) { super(message); }
}

export type Recording = {
  /** Stop and return the audio (16 kHz mono). */
  stop: () => Promise<Float32Array>;
  /** Stop and throw the audio away. */
  cancel: () => void;
};

export function voiceSupported(): boolean {
  return typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined'
    && typeof Worker !== 'undefined' && typeof AudioContext !== 'undefined';
}

/** Ask for the microphone and start recording. `onAutoStop` fires if MAX_SECONDS is reached. */
export async function startRecording(onAutoStop: () => void): Promise<Recording> {
  if (!voiceSupported()) throw new RecorderError('unsupported', 'MediaRecorder or getUserMedia missing');
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    throw new RecorderError(micErrorKind(err), String((err as Error)?.message ?? err));
  }
  const mimeType = pickMimeType((t) => MediaRecorder.isTypeSupported(t));
  const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
  const chunks: Blob[] = [];
  rec.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };
  const release = () => stream.getTracks().forEach((t) => t.stop());
  const timer = window.setTimeout(onAutoStop, MAX_SECONDS * 1000);
  rec.start();

  const finished = () => new Promise<Blob>((resolve) => {
    if (rec.state === 'inactive') return resolve(new Blob(chunks, { type: rec.mimeType }));
    rec.onstop = () => resolve(new Blob(chunks, { type: rec.mimeType }));
    rec.stop();
  });

  return {
    stop: async () => {
      window.clearTimeout(timer);
      const blob = await finished();
      release();
      return decode(blob);
    },
    cancel: () => {
      window.clearTimeout(timer);
      if (rec.state !== 'inactive') rec.stop();
      release();
    },
  };
}

/** Compressed recording -> 16 kHz mono floats. The AudioContext resamples while decoding. */
export async function decode(blob: Blob): Promise<Float32Array> {
  const ctx = new AudioContext({ sampleRate: SAMPLE_RATE });
  try {
    const buf = await ctx.decodeAudioData(await blob.arrayBuffer());
    const channels = Array.from({ length: buf.numberOfChannels }, (_, i) => buf.getChannelData(i));
    return toMono(channels);
  } catch (err) {
    throw new RecorderError('failed', `Could not decode the recording: ${String((err as Error)?.message ?? err)}`);
  } finally {
    void ctx.close();
  }
}
