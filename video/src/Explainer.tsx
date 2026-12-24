import React from "react";
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from "remotion";
// The one data file, written by `uv run python -m falsegreen.explainer` from committed runs.
// Nothing below types a number: counts, ranks and test names all come from here.
import data from "../public/falsegreen.json";

// Colours checked with the dataviz validator on BG (green/red CVD dE 12.9); red also gets an X.
const BG = "#0d1110";
const INK = "#e8ece9";
const DIM = "#7d8a83";
const GREEN = "#28b86d";
const RED = "#c63737";
const MONO = "ui-monospace, 'Cascadia Mono', Consolas, 'Liberation Mono', monospace";

// Scene boundaries in frames at 30 fps (total 1140 = 38 s).
export const T = {
  calm: 0,
  doubt: 150,
  blind: 270,
  scan: 390,
  reveal: 570,
  proof: 810,
  end: 990,
  total: 1140,
};

const COLS = 21;
const CELL = 30;
const GAP = 8;
const GX = 120;
const GY = 180;
const pos = (i: number) => ({
  x: (i % COLS) * (CELL + GAP),
  y: Math.floor(i / COLS) * (CELL + GAP),
});

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.65, 0, 0.35, 1);
const pct = `${Math.round(data.false_alarm_rate * 100)}%`;

const Caption: React.FC<{ from: number; to: number; main: string; sub?: string }> = ({
  from,
  to,
  main,
  sub,
}) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame, [from, from + 12, to - 12, to], [0, 1, 1, 0], clamp);
  return (
    <div style={{ position: "absolute", left: GX, top: 800, opacity: o, fontFamily: MONO }}>
      <div style={{ fontSize: 72, color: INK, lineHeight: 1.15 }}>{main}</div>
      {sub ? <div style={{ fontSize: 44, color: DIM, marginTop: 16 }}>{sub}</div> : null}
    </div>
  );
};

const Square: React.FC<{ i: number; rank: number; wrong: boolean }> = ({ i, rank, wrong }) => {
  const frame = useCurrentFrame();
  const calm = pos(i);
  const sorted = pos(rank - 1);
  const t = interpolate(frame, [T.reveal + 10, T.reveal + 100], [0, 1], { ...clamp, easing: ease });
  const x = calm.x + (sorted.x - calm.x) * t;
  const y = calm.y + (sorted.y - calm.y) * t;
  const appear = interpolate(frame, [i * 0.25, i * 0.25 + 12], [0, 1], clamp);
  // the blind spot: every square pulses together, because "tests pass" scores them all the same
  const pulse = interpolate(frame, [T.blind + 20, T.blind + 35, T.blind + 50], [1, 0.45, 1], clamp);
  // red only after sorting
  const red = wrong ? interpolate(frame, [T.reveal + 115, T.reveal + 135], [0, 1], clamp) : 0;
  // past the line: correct patches dim, so the flagged block (and the missed X's) stand out
  const below = rank > data.flagged && !wrong;
  const dim = below ? interpolate(frame, [T.reveal + 150, T.reveal + 170], [1, 0.3], clamp) : 1;
  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y,
        width: CELL,
        height: CELL,
        borderRadius: 4,
        background: GREEN,
        opacity: appear * pulse * dim,
      }}
    >
      {wrong ? (
        <div
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: 4,
            background: RED,
            opacity: red,
          }}
        >
          <svg width={CELL} height={CELL} style={{ position: "absolute", inset: 0 }}>
            <path
              d={`M8 8L${CELL - 8} ${CELL - 8}M${CELL - 8} 8L8 ${CELL - 8}`}
              stroke={BG}
              strokeWidth={4}
              strokeLinecap="round"
            />
          </svg>
        </div>
      ) : null}
    </div>
  );
};

export const Explainer: React.FC = () => {
  const frame = useCurrentFrame();
  const f = data.focus;
  const gridW = COLS * (CELL + GAP);
  const rows = Math.ceil(data.patches / COLS);
  const gridH = rows * (CELL + GAP);
  const fp = pos(f.rank - 1);
  const zoom = interpolate(frame, [T.proof, T.proof + 45, T.end - 10, T.end + 20], [1, 2.6, 2.6, 1], {
    ...clamp,
    easing: ease,
  });
  const edge = ((zoom - 1) / 1.6) * 140; // fade width grows with the zoom, 0 at rest
  const mask = `linear-gradient(to right, #000 calc(100% - ${edge}px), transparent), linear-gradient(to bottom, #000 calc(100% - ${edge}px), transparent)`;
  const cut = pos(data.flagged);
  const cutO = interpolate(frame, [T.reveal + 140, T.reveal + 160, T.proof - 5, T.proof + 10], [0, 1, 1, 0], clamp);
  const scanX = interpolate(frame, [T.scan + 10, T.scan + 130], [-20, gridW + 10], { ...clamp, easing: ease });
  const scanO = interpolate(frame, [T.scan + 5, T.scan + 15, T.scan + 125, T.scan + 140], [0, 1, 1, 0], clamp);
  const stagesO = interpolate(frame, [T.scan + 20, T.scan + 40, T.reveal + 60, T.reveal + 80], [0, 1, 1, 0], clamp);
  const flick = frame >= T.doubt + 10 && frame < T.blind && [0, 1, 1, 0, 1, 1, 1, 0, 1][Math.floor((frame - T.doubt) / 5) % 9] === 1;
  const proofO = interpolate(frame, [T.proof + 40, T.proof + 60, T.end - 15, T.end], [0, 1, 1, 0], clamp);
  const brandO = interpolate(frame, [T.end + 75, T.end + 95], [0, 1], clamp);
  const gridO = interpolate(frame, [T.end + 60, T.end + 85], [1, 0.25], clamp);

  return (
    <AbsoluteFill style={{ background: BG, fontFamily: MONO, color: INK }}>
      <div style={{ position: "absolute", left: GX, top: 84, fontSize: 30, color: DIM, letterSpacing: 6 }}>
        THE GREEN THAT LIES
      </div>
      <div style={{ position: "absolute", right: 120, top: 88, fontSize: 24, color: DIM }}>
        {data.source.run}
      </div>

      {/* the grid: one square per real test-split patch, in the run's own order */}
      <div
        style={{
          position: "absolute",
          left: GX - 10,
          top: GY - 10,
          width: gridW + 20,
          height: gridH + 20,
          overflow: "hidden",
          opacity: gridO,
          maskImage: mask,
          maskComposite: "intersect",
        }}
      >
        <div
          style={{
            position: "absolute",
            left: 10,
            top: 10,
            width: gridW,
            height: gridH,
            transformOrigin: `${fp.x}px ${fp.y}px`, // the rank-1 square's corner stays put
            scale: zoom,
          }}
        >
          {data.squares.map((s, i) => (
            <Square key={i} i={i} rank={s.rank} wrong={s.wrong} />
          ))}
          {/* the 10% false-alarm line, after the last flagged patch */}
          <div
            style={{
              position: "absolute",
              left: cut.x - GAP / 2 - 1,
              top: cut.y - 8,
              width: 3,
              height: CELL + 16,
              background: INK,
              opacity: cutO,
            }}
          />
          <div style={{ position: "absolute", left: scanX, top: -10, width: 4, height: gridH + 20, background: INK, opacity: scanO }} />
        </div>
      </div>

      {/* doubt: a lone square flickers beside the grid; it is not one of the patches */}
      <div
        style={{
          position: "absolute",
          left: GX + gridW + 100,
          top: GY,
          width: CELL * 2,
          height: CELL * 2,
          borderRadius: 6,
          border: `4px solid ${INK}`,
          opacity: flick ? 1 : 0,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: GX + gridW + 100,
          top: GY + 260,
          fontSize: 40,
          color: DIM,
          opacity: interpolate(frame, [T.blind + 10, T.blind + 25, T.scan - 10, T.scan], [0, 1, 1, 0], clamp),
        }}
      >
        P(wrong) = {data.b0_score.toFixed(3)}
        <br />
        for all {data.patches}
      </div>

      {/* the verifier: its two stages */}
      <div style={{ position: "absolute", left: GX + gridW + 100, top: GY, width: 760, opacity: stagesO }}>
        {[
          ["Stage 1", "reads the diff"],
          ["Stage 2", "runs the repo's own tests", "in a sandbox"],
        ].map(([t, a, b], j) => (
          <div key={t} style={{ border: `2px solid ${DIM}`, borderRadius: 12, padding: "28px 36px", marginBottom: 36 }}>
            <div style={{ fontSize: 48, color: INK }}>{t}</div>
            <div style={{ fontSize: 40, color: DIM, marginTop: 10 }}>
              {a}
              {b ? (
                <>
                  <br />
                  {b}
                </>
              ) : null}
            </div>
            <div
              style={{
                height: 4,
                marginTop: 18,
                background: GREEN,
                width: `${interpolate(frame, [T.scan + 40 + j * 40, T.scan + 120 + j * 40], [0, 100], clamp)}%`,
              }}
            />
          </div>
        ))}
      </div>

      {/* reveal: what the red X and the line mean */}
      <div
        style={{
          position: "absolute",
          left: GX + gridW + 100,
          top: GY,
          width: 820,
          fontSize: 38,
          color: DIM,
          lineHeight: 1.5,
          opacity: interpolate(frame, [T.reveal + 120, T.reveal + 140, T.proof - 5, T.proof + 10], [0, 1, 1, 0], clamp),
        }}
      >
        <div>
          <span style={{ color: RED }}>✕</span> wrong patch (after sorting)
        </div>
        <div>
          <span style={{ color: INK }}>|</span> {pct} false-alarm line
        </div>
        <div style={{ color: INK, marginTop: 30 }}>
          ranks 1–{data.flagged} flagged:
          <br />
          {data.caught} wrong, {data.false_alarms} correct
        </div>
      </div>

      {/* proof: the focus patch, from `uv run python -m falsegreen.demo` */}
      <div style={{ position: "absolute", left: GX + gridW + 100, top: GY - 10, width: 820, opacity: proofO }}>
        <div style={{ fontSize: 44, color: INK }}>rank {f.rank} of {data.patches}</div>
        <div style={{ fontSize: 40, color: INK, marginTop: 8 }}>P(wrong) {f.p_wrong.toFixed(3)}</div>
        <div style={{ fontSize: 34, color: DIM, marginTop: 18 }}>{f.instance}</div>
        <div style={{ fontSize: 34, color: DIM, marginTop: 30 }}>
          {f.tests_broken} newly failing, in {f.files} test files:
        </div>
        {f.tests.slice(0, 5).map((t) => (
          <div key={t} style={{ fontSize: 28, color: INK, marginTop: 10 }}>
            ✕ {t.split("::").pop()}
          </div>
        ))}
        <div style={{ fontSize: 28, color: DIM, marginTop: 10 }}>… {f.tests_broken - 5} more</div>
      </div>

      <Caption from={T.calm + 20} to={T.doubt} main={`${data.patches} AI patches.`} sub="All pass their tests." />
      <Caption from={T.doubt} to={T.blind} main={`${data.wrong} of them are wrong.`} sub="Which ones? The tests can't say." />
      <Caption from={T.blind} to={T.scan} main="'Tests pass' scores them all the same." />
      <Caption from={T.scan} to={T.reveal} main="falsegreen looks again." sub="Stage 1 reads the diff. Stage 2 runs the repo's own tests." />
      <Caption
        from={T.reveal}
        to={T.proof}
        main={`Sorted by P(wrong): ${data.caught} of ${data.wrong} caught`}
        sub={`at ${pct} false alarms (stages 1-2, pre-registered)`}
      />
      <Caption from={T.proof} to={T.end} main={`It breaks ${f.tests_broken} tests that passed before.`} />
      <Caption
        from={T.end}
        to={T.total + 20}
        main={`${data.caught} caught. ${data.missed} missed.`}
        sub={`${data.wrong} wrong patches is a small sample.`}
      />
      <div
        style={{
          position: "absolute",
          right: 120,
          top: 820,
          fontSize: 96,
          fontWeight: 700,
          color: GREEN,
          opacity: brandO,
        }}
      >
        falsegreen
      </div>
    </AbsoluteFill>
  );
};
