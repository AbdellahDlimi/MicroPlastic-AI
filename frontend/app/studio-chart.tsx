"use client";

import { useEffect, useRef } from "react";

export async function loadCurves(url: string, length: number, index: number, signal: AbortSignal) {
  const size = length * 2 * Float32Array.BYTES_PER_ELEMENT;
  const start = size * index;
  const response = await fetch(url, { headers: { Range: `bytes=${start}-${start + size - 1}` }, signal });
  if (!response.ok) throw new Error("Spectre indisponible.");
  const buffer = await response.arrayBuffer();
  const offset = response.status === 206 ? 0 : start;
  if (buffer.byteLength < offset + size) throw new Error("Spectre incomplet.");
  return new Float32Array(buffer, offset, length * 2);
}

export function useCanvas(draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    function render() {
      if (!canvas) return;
      const { width, height } = canvas.getBoundingClientRect();
      if (width < 1 || height < 1) return;
      const ratio = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.scale(ratio, ratio);
      draw(ctx, width, height);
    }
    const observer = new ResizeObserver(render);
    observer.observe(canvas);
    render();
    return () => observer.disconnect();
  }, [draw]);
  return ref;
}

export function SpectrumChart({ axis, values, processed }: { axis: number[]; values: Float32Array; processed: boolean }) {
  const ref = useCanvas((ctx, w, h) => {
    const rect = { left: 43, right: w - 16, top: 16, bottom: h - 31 };
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    ctx.font = "10px 'Segoe UI', sans-serif";
    ctx.fillStyle = "#62736d";
    ctx.strokeStyle = "#e7eeea";
    ctx.textAlign = "right";
    for (let tick = 0; tick <= 4; tick++) {
      const y = rect.bottom - tick * (rect.bottom - rect.top) / 4;
      ctx.beginPath(); ctx.moveTo(rect.left, y); ctx.lineTo(rect.right, y); ctx.stroke();
      ctx.fillText(tick === 4 ? "1.0" : tick === 2 ? "0.5" : tick === 0 ? "0.0" : "", rect.left - 8, y + 3);
    }
    ctx.textAlign = "center";
    const first = axis[0], last = axis.at(-1)!;
    for (const label of [800, 1000, 1200, 1400, 1600, 1800]) {
      const x = rect.left + (label - first) / (last - first) * (rect.right - rect.left);
      ctx.fillText(String(label), x, rect.bottom + 16);
    }
    const path = new Path2D();
    values.forEach((v, index) => {
      const x = rect.left + (axis[index] - first) / (last - first) * (rect.right - rect.left);
      const y = rect.bottom - (v - min) / span * (rect.bottom - rect.top);
      if (index === 0) path.moveTo(x, y); else path.lineTo(x, y);
    });
    const fill = new Path2D(path);
    fill.lineTo(rect.right, rect.bottom);
    fill.lineTo(rect.left, rect.bottom);
    fill.closePath();
    const gradient = ctx.createLinearGradient(0, rect.top, 0, rect.bottom);
    gradient.addColorStop(0, processed ? "#a7b9f367" : "#66c9a955");
    gradient.addColorStop(1, "#ffffff07");
    ctx.fillStyle = gradient; ctx.fill(fill);
    ctx.strokeStyle = processed ? "#4c64aa" : "#087f65";
    ctx.lineWidth = 1.5; ctx.stroke(path);
  });
  return <canvas ref={ref} className="studio-spectrum" role="img"
    aria-label={`Spectre Raman ${processed ? "prétraité" : "mesuré"}, intensité mise à l’échelle`} />;
}
