"use client";

import { useEffect, useRef, useState } from "react";
import { Minus, Plus, RotateCcw } from "lucide-react";

export type Curve = { raman_shift: number[]; intensity: number[] };
export type Spectrum = { raw: Curve; processed: Curve };

function example(): Spectrum {
  const x = Array.from({ length: 600 }, (_, i) => 204 + i * 3);
  const peaks = x.map((value) => [[440, .23, 20], [810, .40, 15], [972, .7, 13], [1160, .48, 16], [1330, .32, 14], [1455, 1.12, 24], [1610, .31, 13], [1730, .2, 24]]
    .reduce((sum, [center, height, width]) => sum + height * Math.exp(-(((value - center) / width) ** 2)), 0));
  return {
    raw: { raman_shift: x, intensity: peaks.map((y, i) => 680 * (y + .24 + i / 2600 + .035 * Math.sin(i * 1.8))) },
    processed: { raman_shift: x, intensity: peaks.map((y) => y / 8) },
  };
}
const illustrative = example();
const margins = { left: 58, top: 20, right: 16, bottom: 40 };
const format = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 });

export function Chart({ spectrum }: { spectrum?: Spectrum }) {
  const [mode, setMode] = useState<keyof Spectrum>("raw");
  const [zoom, setZoom] = useState(1);
  const [point, setPoint] = useState<number | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const curve = (spectrum ?? illustrative)[mode];
  const first = curve.raman_shift[0];
  const last = curve.raman_shift.at(-1)!;
  const inset = (last - first) * (1 - 1 / zoom) / 2;
  const from = first + inset;
  const to = last - inset;

  useEffect(() => {
    const element = canvas.current!;
    function draw() {
      const width = element.clientWidth;
      const height = element.clientHeight;
      const ratio = window.devicePixelRatio || 1;
      element.width = width * ratio;
      element.height = height * ratio;
      const ctx = element.getContext("2d");
      if (!ctx || width <= margins.left + margins.right) return;
      ctx.scale(ratio, ratio);
      const { left, top, right, bottom } = margins;
      const w = width - left - right, h = height - top - bottom;
      const visibleValues = curve.intensity.filter((_, i) => curve.raman_shift[i] >= from && curve.raman_shift[i] <= to);
      const values = visibleValues.length ? visibleValues : curve.intensity;
      const min = Math.min(0, ...values), max = Math.max(...values);
      const range = (max - min || 1) * 1.12;
      const x = (n: number) => left + (n - from) / (to - from) * w;
      const y = (n: number) => top + h - (n - min) / range * h;
      ctx.font = "11px system-ui";
      ctx.fillStyle = "#596d79";
      ctx.strokeStyle = "#e4ebed";
      ctx.lineWidth = 1;
      for (let i = 0; i <= 4; i++) {
        const dy = top + h * i / 4;
        ctx.beginPath(); ctx.moveTo(left, dy); ctx.lineTo(left + w, dy); ctx.stroke();
        ctx.textAlign = "right";
        ctx.fillText(format.format(min + range * (1 - i / 4)), left - 9, dy + 4);
      }
      const ticks = width < 480 ? 3 : 6;
      for (let i = 0; i <= ticks; i++) {
        const dx = left + w * i / ticks;
        ctx.beginPath(); ctx.moveTo(dx, top); ctx.lineTo(dx, top + h); ctx.stroke();
        ctx.textAlign = "center";
        ctx.fillText(format.format(Math.round(from + (to - from) * i / ticks)), dx, top + h + 19);
      }
      ctx.save();
      ctx.beginPath(); ctx.rect(left, top, w, h); ctx.clip();
      ctx.beginPath();
      curve.raman_shift.forEach((shift, i) => {
        if (i === 0) ctx.moveTo(x(shift), y(curve.intensity[i]));
        else ctx.lineTo(x(shift), y(curve.intensity[i]));
      });
      ctx.strokeStyle = "#087b6c";
      ctx.lineWidth = 1.7;
      ctx.stroke();
      if (point !== null && curve.raman_shift[point] !== undefined) {
        const dx = x(curve.raman_shift[point]);
        ctx.beginPath(); ctx.moveTo(dx, top); ctx.lineTo(dx, top + h);
        ctx.strokeStyle = "#60877f";
        ctx.stroke();
        ctx.beginPath(); ctx.arc(dx, y(curve.intensity[point]), 4, 0, Math.PI * 2);
        ctx.fillStyle = "#087b6c"; ctx.fill();
      }
      ctx.restore();
    }
    const observer = new ResizeObserver(draw);
    observer.observe(element);
    draw();
    return () => observer.disconnect();
  }, [curve, from, to, point]);

  return <section className="card chart-card" aria-labelledby="chart-title">
    <div className="card-heading"><div><h2 id="chart-title">Spectre Raman</h2><p>{spectrum ? `${format.format(curve.raman_shift.length)} points affichés` : "Exemple illustratif"}</p></div>
      <div className="segmented" aria-label="Courbe affichée">
        <button aria-pressed={mode === "raw"} onClick={() => {setMode("raw"); setPoint(null);}}>Brut</button>
        <button aria-pressed={mode === "processed"} onClick={() => {setMode("processed"); setPoint(null);}}>Prétraité</button>
      </div>
    </div>
    <div className="plot-tools"><span>{mode === "raw" ? "Intensité mesurée" : "Intensité normalisée"}</span><div>
      <button className="icon-button" title="Zoom arrière" aria-label="Zoom arrière" disabled={zoom === 1} onClick={() => setZoom(Math.max(1, zoom / 1.5))}><Minus size={15}/></button>
      <button className="icon-button" title="Zoom avant" aria-label="Zoom avant" disabled={zoom === 8} onClick={() => setZoom(Math.min(8, zoom * 1.5))}><Plus size={15}/></button>
      <button className="icon-button" title="Réinitialiser le zoom" aria-label="Réinitialiser le zoom" disabled={zoom === 1} onClick={() => setZoom(1)}><RotateCcw size={14}/></button>
    </div></div>
    <div className="plot">
      <canvas ref={canvas} role="img" aria-label="Graphique de l’intensité en fonction du déplacement Raman"
        onPointerLeave={() => setPoint(null)}
        onPointerMove={(event) => {
          const rect = event.currentTarget.getBoundingClientRect();
          const fraction = (event.clientX - rect.left - margins.left) / (rect.width - margins.left - margins.right);
          if (fraction < 0 || fraction > 1) { setPoint(null); return; }
          const target = from + fraction * (to - from);
          let nearest = 0;
          curve.raman_shift.forEach((shift, i) => {
            if (Math.abs(shift - target) < Math.abs(curve.raman_shift[nearest] - target)) nearest = i;
          });
          setPoint(nearest);
        }} />
      {point !== null && curve.raman_shift[point] !== undefined &&
        <span className="tooltip">{format.format(curve.raman_shift[point])} cm⁻¹ · {format.format(curve.intensity[point])}</span>}
    </div>
    <div className="axis-label">Déplacement Raman (cm⁻¹)</div>
  </section>;
}
