"use client";
import { memo, useEffect, useRef } from "react";

const range = (n: number) => Array.from({ length: n }, (_, i) => i);
const noise = (i: number) => ((i * 16807) % 65521) / 65521;
const face =
  "M -206 -8 Q -222 0 -206 8 L -18 101 Q 0 110 18 101 L 206 8 Q 222 0 206 -8 L 18 -101 Q 0 -110 -18 -101 Z";
const lip = "M-214 0 Q-214 4 -206 8 L-18 101 Q0 110 18 101 L206 8 Q214 4 214 0";
function Lens({ y, k, etched }: { y: number; k: number; etched?: boolean }) {
  return (
    <g transform={`translate(0 ${y}) scale(${k})`}>
      <path
        d={face}
        transform="translate(0 19)"
        fill="url(#base)"
        stroke="url(#edge)"
        strokeWidth="1.6"
      />
      <path
        d={
          lip +
          " V19 Q214 23 206 27 L18 120 Q0 129 -18 120 L-206 27 Q-214 23 -214 19Z"
        }
        fill="url(#wall)"
      />
      {[1, 4, 13, 16, 19].map((n) => (
        <path
          key={n}
          d={lip}
          transform={`translate(0 ${n})`}
          fill="none"
          stroke="url(#edge)"
          opacity={n === 19 ? 1 : 0.48}
          strokeWidth={n === 19 ? 1.8 : 0.65}
        />
      ))}
      <path d={face} fill="url(#crystal)" stroke="url(#edge)" strokeWidth="2" />
      <path
        d={face}
        transform="scale(.978 .958)"
        stroke="#e1f9ff"
        opacity=".45"
        strokeWidth=".75"
        fill="url(#shine)"
      />
      <path
        d={face}
        transform="scale(.92 .91)"
        fill="none"
        stroke="url(#edge)"
        strokeWidth="1"
      />
      <g transform="scale(1 .50)" fill="none" stroke="#b7f0ff">
        {[51, 58, 93, 97, 113, 122, 130].map((r, i) => (
          <circle
            r={r}
            key={r}
            opacity={i % 3 === 0 ? 0.73 : 0.29}
            strokeWidth={i === 2 ? 2 : 1}
            strokeDasharray={
              i === 5 ? "1 5" : i === 2 ? "80 10 7 4 16 12" : undefined
            }
          />
        ))}
        <circle
          r="118"
          pathLength="100"
          strokeDasharray=".16 .84"
          strokeWidth="6"
          opacity=".52"
        />
        <circle
          r="110"
          pathLength="100"
          strokeDasharray=".12 4.88"
          strokeWidth="13"
        />
        <circle r="41" strokeWidth="3" strokeDasharray="36 12" opacity=".66" />
        {range(4).map((i) => (
          <g key={i} transform={`rotate(${i * 90})`}>
            <path
              d="M 136 0H187 M 128 -15 L150 -15 L166 -31 M 128 15 L150 15 L166 31 M119 -48 L126 -48 L148 -26 M119 48 L126 48 L148 26"
              opacity=".63"
            />
            <circle cx="166" cy="0" r="3" fill="white" />
          </g>
        ))}
        {etched && (
          <g opacity=".62" strokeWidth=".86">
            {range(36).map((i) => (
              <path
                key={i}
                transform={`rotate(${i * 10})`}
                d={`M 64 0 L ${69 + (i % 5) * 3} 0 l 6 6 h 6`}
              />
            ))}
          </g>
        )}
      </g>
      <path d={lip} stroke="url(#edge)" strokeWidth="2.5" fill="none" />
      <path
        d="M-190 17L-26 98 M4 105L198 12"
        fill="none"
        stroke="white"
        strokeWidth=".7"
      />
      {[-1, 1].map((i) => (
        <g key={i} transform={`scale(${i} 1) translate(0 11)`}>
          <path
            d="M22 99L194 14"
            stroke="#89f8ff"
            opacity=".66"
            strokeDasharray="7 6 2 4"
            strokeWidth="2"
          />
          <path
            d="M42 89L116 52"
            stroke="white"
            strokeWidth="2.2"
            opacity=".87"
          />
          <ellipse
            cx="80"
            cy="70"
            rx="60"
            ry="12"
            transform="rotate(-26 80 70)"
            fill="url(#pulse)"
          />
        </g>
      ))}
    </g>
  );
}

const Optics = memo(function Optics() {
  return (
    <svg
      aria-hidden="true"
      className="optics"
      viewBox="-350 -315 700 630"
      fill="none"
    >
      <defs>
        <linearGradient id="base" x2=".85" y2=".7">
          <stop stopColor="#36589e" stopOpacity=".2" />
          <stop offset=".45" stopColor="#094c99" stopOpacity=".54" />
          <stop offset="1" stopColor="#6659f1" stopOpacity=".45" />
        </linearGradient>
        <linearGradient id="crystal" x1=".1" x2=".78" y2=".8">
          <stop stopColor="#bcfaff" stopOpacity=".68" />
          <stop offset=".21" stopColor="#8eafff" stopOpacity=".37" />
          <stop offset=".46" stopColor="#185ecb" stopOpacity=".26" />
          <stop offset=".72" stopColor="#57caff" stopOpacity=".38" />
          <stop offset=".95" stopColor="#bb9aff" stopOpacity=".38" />
          <stop offset="1" stopColor="#e7fcff" stopOpacity=".9" />
        </linearGradient>
        <linearGradient id="shine" x1=".02" x2=".9" y2=".35">
          <stop stopColor="white" stopOpacity=".05" />
          <stop offset=".29" stopColor="white" stopOpacity=".28" />
          <stop offset=".36" stopColor="#bdeaff" stopOpacity=".09" />
          <stop offset=".8" stopColor="#819cff" stopOpacity="0" />
          <stop offset="1" stopColor="white" stopOpacity=".37" />
        </linearGradient>
        <linearGradient id="edge">
          {[
            "#fff",
            "#6effff",
            "#eeffff",
            "#4ebdff",
            "#fff",
            "#d1ffff",
            "#588ce0",
            "#ebedff",
            "#bfa5ff",
            "#fff",
          ].map((c, i) => (
            <stop key={i} offset={i / 9} stopColor={c} />
          ))}
        </linearGradient>
        <linearGradient id="wall">
          {[
            "#fff",
            "#6aa9da",
            "#0b4490",
            "#44cbfa",
            "#0e477e",
            "#1750b4",
            "#ccfaff",
            "#184797",
            "#5066be",
            "#1f37a5",
            "#a8affc",
            "#7245d1",
            "#ecfeff",
          ].map((c, i) => (
            <stop
              key={i}
              offset={i / 12}
              stopColor={c}
              stopOpacity={i % 2 ? 0.55 : 0.92}
            />
          ))}
        </linearGradient>
        <radialGradient id="pulse">
          <stop stopColor="white" />
          <stop offset=".14" stopColor="#bcffff" stopOpacity=".95" />
          <stop offset=".4" stopColor="#56eaff" stopOpacity=".5" />
          <stop offset="1" stopColor="#188aff" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="aura">
          <stop stopColor="#009fff" stopOpacity=".65" />
          <stop offset="1" stopColor="#1557ff" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="beam" x2="0" y2="1">
          <stop stopColor="#76eaff" stopOpacity="0" />
          <stop offset=".5" stopColor="#caffff" />
          <stop offset="1" stopColor="#8f7fff" stopOpacity="0" />
        </linearGradient>
        <g id="star">
          <circle r="11" fill="url(#pulse)" />
          <path d="M-12 0L-1 -1L0 -11L1 -1L12 0L1 1L0 11L-1 1Z" fill="white" />
        </g>
      </defs>
      <ellipse rx="330" ry="270" fill="url(#aura)" opacity=".56" />
      <g className="tracks" stroke="url(#edge)">
        <ellipse
          rx="304"
          ry="137"
          transform="rotate(11)"
          opacity=".48"
          strokeWidth=".7"
        />
        <ellipse
          rx="311"
          ry="136"
          transform="rotate(-14)"
          opacity=".64"
          strokeDasharray="2 6"
        />
        <ellipse rx="332" ry="162" opacity=".2" strokeWidth=".75" />
        <circle r="275" opacity=".15" strokeDasharray="1 7" />
        <path
          d="M-330 0H330 M0 -298V307"
          strokeWidth=".65"
          opacity=".38"
          strokeDasharray="3 6"
        />
      </g>
      {range(110).map((i) => (
        <circle
          key={i}
          cx={Math.round(640 * noise(i * 41 + 3) - 320)}
          cy={Math.round(510 * noise(i * i + 731) - 255)}
          r={i % 7 === 0 ? 1.6 : 0.8}
          fill={i % 3 ? "#a9d9ff" : "#fff"}
          opacity={0.22 + (i % 7) * 0.1}
        />
      ))}
      <g className="assembly">
        <ellipse cy="176" rx="230" ry="85" fill="url(#aura)" />
        <g className="optic-bottom">
          <Lens y={139} k={1} />
        </g>
        <g className="optic-mid">
          <Lens y={74} k={0.98} etched />
        </g>
        <g transform="translate(0 -13)">
          <ellipse rx="145" ry="165" fill="url(#aura)" />
          <ellipse rx="110" cy="91" ry="39" fill="url(#pulse)" />
          {range(31).map((i) => (
            <path
              key={i}
              d={`M${Math.round(255 * noise(i + 19) - 127)} -169v290`}
              stroke="url(#beam)"
              strokeWidth={i % 4 === 0 ? 1.35 : 0.65}
              opacity={0.1 + (i % 4) * 0.08}
            />
          ))}
          <path d="M0 -210V186" stroke="url(#beam)" strokeWidth="3" />
          <g stroke="#cdfaff" strokeWidth="1.2" fill="url(#crystal)">
            <path d="M0 -73 L72 0 L0 75 L-72 0 Z" />
            <path d="M0 -73 L-17 28 L0 75 L17 -26Z M-72 0L-17 28L72 0L17 -26 Z" />
            <path
              d="M0 -73L-72 0L-17 28Z M72 0L0 75L-17 28Z"
              fill="url(#shine)"
            />
            <path d="M0 -49 L48 0 L0 49 L-48 0Z" strokeDasharray="1 4" />
          </g>
          <circle r="99" fill="url(#pulse)" />
          <ellipse rx="155" ry="6" fill="url(#pulse)" />
          <use href="#star" transform="scale(2.8)" />
          {range(28).map((i) => (
            <circle
              cx={Math.round(284 * noise(i * 4 + 79) - 142)}
              cy={Math.round(130 * noise(i * i + 2) - 67)}
              r={i % 4 === 0 ? 2 : 1}
              fill="#c2ffff"
              key={i}
            />
          ))}
        </g>
        <g className="optic-top">
          <Lens y={-160} k={1} etched />
          <ellipse cy="-160" rx="89" ry="45" fill="url(#pulse)" opacity=".57" />
          <use href="#star" x="-199" y="-169" />
          <use href="#star" x="177" y="-134" />
        </g>
      </g>
      <g className="orbit">
        <path
          d="M-300 94 C-270 178 182 108 290 -43"
          stroke="url(#edge)"
          strokeWidth=".8"
          opacity=".6"
        />
        <path
          d="M-310 100 C-278 189 195 108 296 -38"
          stroke="url(#edge)"
          strokeDasharray="1 5"
          opacity=".72"
        />
        <use href="#star" x="-276" y="-100" />
        <use href="#star" x="252" y="-5" />
        <use href="#star" x="-210" y="131" />
        <use href="#star" x="264" y="111" />
      </g>
    </svg>
  );
});

export function Core({
  phase,
}: {
  phase: "rest" | "focus" | "review" | "working";
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const media = matchMedia("(prefers-reduced-motion: reduce)");
    let x = 0,
      y = 0,
      vx = 0,
      vy = 0,
      tx = 0,
      ty = 0,
      frame = 0,
      visible = false;
    const tick = () => {
      frame = 0;
      vx = (vx + (tx - x) * 0.095) * 0.73;
      vy = (vy + (ty - y) * 0.095) * 0.73;
      x += vx;
      y += vy;
      el.style.setProperty("--roll", x * 7 + "deg");
      el.style.setProperty("--pitch", -y * 12 + "deg");
      el.style.setProperty("--drift", x * 12 + "px");
      if (
        Math.abs(vx) + Math.abs(vy) + Math.abs(tx - x) + Math.abs(ty - y) >
        0.005
      )
        wake();
    };
    function wake() {
      if (visible && !document.hidden && !media.matches && !frame)
        frame = requestAnimationFrame(tick);
    }
    function reset() {
      tx = ty = 0;
      el.classList.toggle(
        "quiet",
        document.hidden || !visible || media.matches,
      );
      wake();
    }
    const observer = new IntersectionObserver((entries) => {
      visible = entries[0].isIntersecting;
      reset();
    });
    observer.observe(el);
    function move(e: PointerEvent) {
      if (!visible || media.matches || e.pointerType === "touch") return;
      const r = el.getBoundingClientRect();
      tx = Math.max(-1, Math.min(1, ((e.clientX - r.left) * 2) / r.width - 1));
      ty = Math.max(-1, Math.min(1, ((e.clientY - r.top) * 2) / r.height - 1));
      wake();
    }
    function scroll() {
      if (visible) {
        ty = Math.min(1, window.scrollY / 500);
        wake();
      }
    }
    window.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("scroll", scroll, { passive: true });
    document.addEventListener("visibilitychange", reset);
    media.addEventListener("change", reset);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("scroll", scroll);
      document.removeEventListener("visibilitychange", reset);
      media.removeEventListener("change", reset);
    };
  }, []);
  return (
    <div aria-hidden="true" ref={ref} className={"core " + phase}>
      <Optics />
    </div>
  );
}
