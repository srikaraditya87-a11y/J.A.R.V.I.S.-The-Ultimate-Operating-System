"use client";

import { useEffect, useRef } from "react";
import type { AudioBands } from "./neuralStimulus";

/**
 * Local-only Web Audio API AnalyserNode hook.
 * Reads live microphone FFT bands (bass, mid, high) purely in browser RAM to drive
 * physical neural-network vibration when enabled; gracefully stays silent if denied.
 */
export function useAudioReactivity(enabled: boolean): React.MutableRefObject<AudioBands> {
  const bandsRef = useRef<AudioBands>({ bass: 0, mid: 0, high: 0 });

  useEffect(() => {
    if (!enabled || typeof window === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      bandsRef.current = { bass: 0, mid: 0, high: 0 };
      return;
    }

    let cancelled = false;
    let rafId = 0;
    let stream: MediaStream | null = null;
    let audioCtx: AudioContext | null = null;

    async function initMicAnalyser() {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true },
          video: false,
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }

        audioCtx = new AudioContext();
        const source = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.72;
        source.connect(analyser);

        const bins = new Uint8Array(analyser.frequencyBinCount);

        const sample = () => {
          if (cancelled) return;
          analyser.getByteFrequencyData(bins);

          const avg = (start: number, end: number) => {
            let sum = 0;
            const clampedEnd = Math.min(bins.length, end);
            const len = Math.max(1, clampedEnd - start);
            for (let i = start; i < clampedEnd; i++) sum += bins[i];
            return sum / (len * 255);
          };

          bandsRef.current = {
            bass: avg(1, 10),
            mid: avg(10, 42),
            high: avg(42, 96),
          };
          rafId = window.requestAnimationFrame(sample);
        };

        rafId = window.requestAnimationFrame(sample);
      } catch {
        bandsRef.current = { bass: 0, mid: 0, high: 0 };
      }
    }

    void initMicAnalyser();

    return () => {
      cancelled = true;
      if (rafId) window.cancelAnimationFrame(rafId);
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (audioCtx) void audioCtx.close();
      bandsRef.current = { bass: 0, mid: 0, high: 0 };
    };
  }, [enabled]);

  return bandsRef;
}
