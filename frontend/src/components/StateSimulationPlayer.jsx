import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from "lucide-react";

const SPEEDS = [0.5, 1, 2];
const BASE_INTERVAL_MS = 1400;

/** Step-by-step playback control bar for a dry-run state simulation
 * (see api.simulateStateGraph). Drives which node lights up on the canvas
 * and shows the live state-variable snapshot for the current step -- no
 * side effects, this only replays data the backend already computed. */
export default function StateSimulationPlayer({ steps, onActiveIndexChange }) {
  const [index, setIndex] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const timerRef = useRef(null);

  useEffect(() => {
    onActiveIndexChange(index >= 0 && index < steps.length ? index : null);
  }, [index, steps.length, onActiveIndexChange]);

  useEffect(() => {
    setIndex(-1);
    setPlaying(false);
  }, [steps]);

  useEffect(() => {
    if (!playing) return undefined;
    if (index >= steps.length - 1) {
      setPlaying(false);
      return undefined;
    }
    timerRef.current = setTimeout(() => setIndex((i) => i + 1), BASE_INTERVAL_MS / speed);
    return () => clearTimeout(timerRef.current);
  }, [playing, index, speed, steps.length]);

  function stepForward() {
    setPlaying(false);
    setIndex((i) => Math.min(steps.length - 1, i + 1));
  }
  function stepBackward() {
    setPlaying(false);
    setIndex((i) => Math.max(-1, i - 1));
  }
  function reset() {
    setPlaying(false);
    setIndex(-1);
  }
  function togglePlay() {
    if (index >= steps.length - 1) setIndex(-1);
    setPlaying((p) => !p);
  }

  const current = index >= 0 ? steps[index] : null;

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="flex-between" style={{ marginBottom: 14 }}>
        <div className="section-label" style={{ marginBottom: 0 }}>Simulation Playback</div>
        <div className="flex-gap">
          {SPEEDS.map((s) => (
            <button
              key={s}
              className={"btn ghost sm" + (speed === s ? " active-speed" : "")}
              onClick={() => setSpeed(s)}
              style={speed === s ? { color: "var(--text)", borderColor: "var(--accent)" } : undefined}
            >
              {s}x
            </button>
          ))}
        </div>
      </div>

      <div className="flex-gap" style={{ marginBottom: 16 }}>
        <button className="btn ghost sm" onClick={reset} title="Reset"><RotateCcw size={14} /></button>
        <button className="btn ghost sm" onClick={stepBackward} disabled={index < 0} title="Step back"><ChevronLeft size={14} /></button>
        <button className="btn sm" onClick={togglePlay} title={playing ? "Pause" : "Play"}>
          {playing ? <Pause size={14} /> : <Play size={14} />}
          {playing ? "Pause" : "Play"}
        </button>
        <button className="btn ghost sm" onClick={stepForward} disabled={index >= steps.length - 1} title="Step forward"><ChevronRight size={14} /></button>
        <span className="row-sub" style={{ marginLeft: 6 }}>
          {index >= 0 ? `Step ${index + 1} of ${steps.length}` : `${steps.length} steps ready`}
        </span>
      </div>

      <div className="state-sim-progress">
        {steps.map((s, i) => (
          <div
            key={s.state_id}
            className={"state-sim-dot" + (i === index ? " active" : i < index ? " done" : "")}
            title={s.label}
            onClick={() => { setPlaying(false); setIndex(i); }}
          />
        ))}
      </div>

      {current ? (
        <div style={{ marginTop: 16 }}>
          <div className="row-title" style={{ marginBottom: 4 }}>{current.label}</div>
          {current.note && <div className="row-sub" style={{ marginBottom: 10 }}>{current.note}</div>}
          <div className="output-block" style={{ maxHeight: 160 }}>
            {JSON.stringify(current.data, null, 2)}
          </div>
        </div>
      ) : (
        <div className="row-sub" style={{ marginTop: 6 }}>Press Play or step forward to begin.</div>
      )}
    </div>
  );
}
