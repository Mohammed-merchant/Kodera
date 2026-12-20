"use client";

// Signature element: the call recording as a split waveform, caller above the line, agent below
// (the two channels of our stereo recording), with play, speed and click-to-seek. The transcript
// beside it follows playback through onTime. Peaks are computed in the browser from the audio.
import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button, IconButton } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/data";
import { cn } from "@/lib/cn";

const BARS = 160;

function peaks(buffer: AudioBuffer, channel: number): number[] {
  const data = buffer.getChannelData(Math.min(channel, buffer.numberOfChannels - 1));
  const size = Math.floor(data.length / BARS) || 1;
  const out: number[] = [];
  for (let b = 0; b < BARS; b++) {
    let max = 0;
    for (let i = b * size; i < (b + 1) * size && i < data.length; i += 4) max = Math.max(max, Math.abs(data[i]));
    out.push(max);
  }
  const top = Math.max(0.01, ...out);
  return out.map((v) => v / top);
}

/** seekTo: a request to jump to `ms` and play; `at` makes a repeated request to the same spot count. */
export function CallPlayer({ url, onTime, seekTo }: { url: string; onTime?: (ms: number) => void; seekTo?: { ms: number; at: number } | null }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [wave, setWave] = useState<{ caller: number[]; agent: number[] } | null>(null);
  const [failed, setFailed] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [t, setT] = useState(0);
  const [dur, setDur] = useState(0);
  const [rate, setRate] = useState(1);

  useEffect(() => {
    let alive = true;
    fetch(url)
      .then((r) => r.arrayBuffer())
      .then((buf) => new AudioContext().decodeAudioData(buf))
      .then((b) => alive && setWave({ caller: peaks(b, 0), agent: peaks(b, 1) }))
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [url]);

  useEffect(() => {
    if (seekTo && audio.current) {
      audio.current.currentTime = seekTo.ms / 1000;
      void audio.current.play();
    }
  }, [seekTo]);

  const toggle = () => {
    const a = audio.current;
    if (!a) return;
    if (a.paused) void a.play(); else a.pause();
  };
  const seekFraction = (f: number) => {
    if (audio.current && dur) audio.current.currentTime = Math.max(0, Math.min(1, f)) * dur;
  };
  const progress = dur ? t / dur : 0;
  const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

  return (
    <div className="grid gap-2 rounded-lg border border-border bg-surface-2 p-3">
      <audio
        ref={audio}
        src={url}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onLoadedMetadata={(e) => setDur(e.currentTarget.duration)}
        onTimeUpdate={(e) => { setT(e.currentTarget.currentTime); onTime?.(e.currentTarget.currentTime * 1000); }}
      />
      <div className="flex items-center gap-3">
        <IconButton label={playing ? "Pause" : "Play"} variant="primary" onClick={toggle}>{playing ? <Pause /> : <Play />}</IconButton>
        <div
          role="slider"
          tabIndex={0}
          aria-label="Position in the recording"
          aria-valuemin={0}
          aria-valuemax={Math.round(dur)}
          aria-valuenow={Math.round(t)}
          aria-valuetext={`${mmss(t)} of ${mmss(dur)}`}
          onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seekFraction((e.clientX - r.left) / r.width); }}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") seekFraction(progress + 5 / (dur || 1));
            if (e.key === "ArrowLeft") seekFraction(progress - 5 / (dur || 1));
            if (e.key === " ") { e.preventDefault(); toggle(); }
          }}
          className="relative h-16 flex-1 cursor-pointer"
        >
          {!wave && !failed && <Skeleton className="h-full w-full" />}
          {failed && <p className="pt-5 text-sm text-ink-3">The waveform could not be drawn; the audio still plays.</p>}
          {wave && (
            <svg viewBox={`0 0 ${BARS} 64`} preserveAspectRatio="none" className="h-full w-full" aria-hidden>
              {wave.caller.map((v, i) => (
                <rect key={`c${i}`} x={i + 0.15} width={0.7} y={32 - Math.max(0.5, v * 30)} height={Math.max(0.5, v * 30)}
                  className={cn(i / BARS <= progress ? "fill-ink" : "fill-border-strong")} />
              ))}
              {wave.agent.map((v, i) => (
                <rect key={`a${i}`} x={i + 0.15} width={0.7} y={32} height={Math.max(0.5, v * 30)}
                  className={cn(i / BARS <= progress ? "fill-accent" : "fill-accent-soft")} />
              ))}
              <line x1={progress * BARS} x2={progress * BARS} y1={0} y2={64} strokeWidth={0.4} className="stroke-ink" />
            </svg>
          )}
        </div>
      </div>
      <div className="flex items-center gap-3 text-xs text-ink-3">
        <span className="font-mono tabular">{mmss(t)} / {mmss(dur)}</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-sm bg-ink" aria-hidden />Caller</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-2 rounded-sm bg-accent" aria-hidden />Agent</span>
        <span className="ml-auto inline-flex gap-1" role="group" aria-label="Playback speed">
          {[1, 1.5, 2].map((r) => (
            <Button key={r} size="sm" variant={rate === r ? "secondary" : "ghost"} aria-pressed={rate === r}
              onClick={() => { setRate(r); if (audio.current) audio.current.playbackRate = r; }}>{r}×</Button>
          ))}
        </span>
      </div>
    </div>
  );
}
