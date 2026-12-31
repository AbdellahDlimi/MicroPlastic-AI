"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent, MouseEvent } from "react";
import {
  Activity, ArrowRight, BarChart3, Check, ChevronDown, ChevronRight, CircleHelp, Clock3,
  Crosshair, Download, ExternalLink, FlaskConical, Layers3, Map, ScanLine,
} from "lucide-react";
import "./studio.css";

type Point = [col: number, row: number, x: number, y: number, reference: string, prediction: string];
type Grid = { width: number; height: number; points: Point[] };
type MapInfo = { id: string; total: number; plastic: number; polymers: number; errors: number };
type Score = { model: string; task: string; accuracy: number; precision: number; recall: number; f1: number; mcc: number };
type Catalog = { maps: MapInfo[]; performance: Score[]; axis: number[]; derivative: number; testPoints: number; source: string };
type Visit = { id: string; at: string };
type Mode = "polymères" | "détection" | "erreurs";
type Section = "Analyse" | "Performance" | "Historique";

const fmt = new Intl.NumberFormat("fr-FR");
const coordinate = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 1 });
const time = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" });
const root = "/rampi";
const historyKey = "microplastic.rampi.visits";
const background = "#2b3d49";
const materials: Record<string, [string, string, string]> = {
  blank: ["Fond", "Fond de la lame", background],
  polyethylene: ["PE", "Polyéthylène", "#43d9a0"],
  polypropylene: ["PP", "Polypropylène", "#55c8f1"],
  polyoxymethylene: ["POM", "Polyoxyméthylène", "#ae88f2"],
  "polyethylene terephthalate": ["PET", "Polyéthylène téréphtalate", "#ffc36a"],
  "poly (methyl methacrylate)": ["PMMA", "Polyméthacrylate de méthyle", "#fb8b9f"],
  "acrylonitrile butadiene styrene": ["ABS", "Acrylonitrile butadiène styrène", "#fa9469"],
  polycarbonate: ["PC", "Polycarbonate", "#c5e577"],
  nylon: ["PA", "Polyamide", "#7d92ee"],
  polyester: ["PES", "Polyester", "#ed8fda"],
  polystyrene: ["PS", "Polystyrène", "#5ee0df"],
  polytetrafluoroethylene: ["PTFE", "Polytétrafluoroéthylène", "#f1a5b2"],
  polyurethane: ["PU", "Polyuréthane", "#dfb784"],
  "polyvinyl chloride": ["PVC", "Polychlorure de vinyle", "#a6c5ff"],
  silicone: ["Silicone", "Silicone", "#f3df88"],
};
const material = (value: string) => materials[value] ?? [value, value, "#f8d67c"];
const scopes = [
  ["détection", "Détection"],
  ["identification_sur_plastiques_annotés", "Identification"],
  ["chaîne_complète", "Chaîne complète"],
] as const;

async function loadJson<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error("Les données de démonstration sont indisponibles.");
  return response.json();
}

function useCanvas(draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void) {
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

function mapColor(point: Point, side: 4 | 5, mode: Mode) {
  if (mode === "polymères") return material(point[side])[2];
  if (mode === "détection") return point[side] === "blank" ? background : "#54dbbc";
  if (point[4] !== "blank" && point[5] === "blank") return "#f1a568";
  if (point[4] === "blank" && point[5] !== "blank") return "#f17299";
  return point[4] === "blank" ? background : "#47b9a1";
}

function PlotMap({ grid, side, mode, active, select }: {
  grid: Grid; side: 4 | 5; mode: Mode; active: number; select: (index: number) => void;
}) {
  function bounds(w: number, h: number) {
    const cell = Math.min((w - 12) / grid.width, (h - 12) / grid.height);
    return { cell, x: (w - cell * grid.width) / 2, y: (h - cell * grid.height) / 2 };
  }
  const ref = useCanvas((ctx, w, h) => {
    const { cell, x, y } = bounds(w, h);
    const gap = Math.min(1.25, cell * 0.17);
    grid.points.forEach((p) => {
      ctx.fillStyle = mapColor(p, side, mode);
      ctx.fillRect(x + p[0] * cell + gap / 2, y + p[1] * cell + gap / 2, cell - gap, cell - gap);
    });
    const point = grid.points[active];
    if (point) {
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = Math.max(1, Math.min(2, cell / 3));
      ctx.strokeRect(x + point[0] * cell - 0.15, y + point[1] * cell - 0.15, cell + 0.3, cell + 0.3);
    }
  });
  function selectCell(col: number, row: number) {
    const index = grid.points.findIndex((p) => p[0] === col && p[1] === row);
    if (index !== -1) select(index);
  }
  function click(event: MouseEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const { cell, x, y } = bounds(rect.width, rect.height);
    selectCell(Math.floor((event.clientX - rect.left - x) / cell), Math.floor((event.clientY - rect.top - y) / cell));
  }
  function keys(event: KeyboardEvent<HTMLCanvasElement>) {
    const steps: Record<string, [number, number]> = {
      ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
    };
    const step = steps[event.key];
    if (!step) return;
    event.preventDefault();
    const p = grid.points[active];
    if (p) selectCell(p[0] + step[0], p[1] + step[1]);
  }
  const label = side === 4 ? "Annotations RaMPI" : "Prédiction PLS-DA";
  return <div className="studio-map-panel">
    <div className="studio-map-caption"><span className={side === 4 ? "reference" : "prediction"} />{label}</div>
    <canvas ref={ref} className="studio-map-canvas" tabIndex={0} onClick={click} onKeyDown={keys}
      aria-label={`${label}. Cliquez sur un point ou utilisez les flèches pour le sélectionner.`} />
  </div>;
}

function SpectrumChart({ axis, values, processed }: { axis: number[]; values: Float32Array; processed: boolean }) {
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

export default function Studio() {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [mapId, setMapId] = useState("");
  const [grid, setGrid] = useState<Grid | null>(null);
  const [section, setSection] = useState<Section>("Analyse");
  const [mode, setMode] = useState<Mode>("polymères");
  const [active, setActive] = useState(0);
  const [processed, setProcessed] = useState(false);
  const [curves, setCurves] = useState<Float32Array | null>(null);
  const [error, setError] = useState("");
  const [curveError, setCurveError] = useState(false);
  const [visits, setVisits] = useState<Visit[]>([]);
  const [scope, setScope] = useState<string>(scopes[0][0]);
  const info = catalog?.maps.find((entry) => entry.id === mapId);
  const point = grid?.points[active];
  const published = catalog?.performance.find((entry) => entry.model === "PLS-DA" && entry.task === "détection");
  const axis = catalog?.axis;

  useEffect(() => {
    const controller = new AbortController();
    loadJson<Catalog>(`${root}/index.json`, controller.signal).then((data) => {
      setCatalog(data);
      setMapId(data.maps[0]?.id ?? "");
    }).catch(() => { if (!controller.signal.aborted) setError("Données RaMPI indisponibles. Générez les fichiers du studio avec la commande indiquée dans le README."); });
    try {
      const stored = JSON.parse(localStorage.getItem(historyKey) ?? "[]");
      if (Array.isArray(stored)) setVisits(stored.filter((item) => typeof item?.id === "string" && Number.isFinite(Date.parse(item.at))));
    } catch { /* Un stockage indisponible ne bloque pas l'analyse. */ }
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!mapId) return;
    const controller = new AbortController();
    setGrid(null);
    setError("");
    setCurves(null);
    loadJson<Grid>(`${root}/${mapId}.json`, controller.signal).then((data) => {
      const center = [data.width / 2, data.height / 2];
      let choice = 0, distance = Infinity;
      data.points.forEach((p, i) => {
        const delta = (p[0] - center[0]) ** 2 + (p[1] - center[1]) ** 2;
        if (p[4] !== "blank" && p[4] === p[5] && delta < distance) { choice = i; distance = delta; }
      });
      setActive(choice);
      setGrid(data);
    }).catch(() => { if (!controller.signal.aborted) setError("Impossible de charger cette carte."); });
    return () => controller.abort();
  }, [mapId]);

  useEffect(() => {
    if (!grid || !mapId) return;
    setVisits((previous) => {
      const next = [{ id: mapId, at: new Date().toISOString() }, ...previous.filter((v) => v.id !== mapId)].slice(0, 12);
      try { localStorage.setItem(historyKey, JSON.stringify(next)); } catch { /* Session uniquement. */ }
      return next;
    });
  }, [grid, mapId]);

  useEffect(() => {
    if (!axis || !grid || !mapId) return;
    const controller = new AbortController();
    const size = axis.length * 2 * Float32Array.BYTES_PER_ELEMENT;
    const start = size * active;
    setCurves(null);
    setCurveError(false);
    fetch(`${root}/${mapId}.bin`, { headers: { Range: `bytes=${start}-${start + size - 1}` }, signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error();
        const buffer = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        const offset = response.status === 206 ? 0 : start;
        if (buffer.byteLength < offset + size) throw new Error();
        setCurves(new Float32Array(buffer, offset, axis.length * 2));
      }).catch(() => { if (!controller.signal.aborted) setCurveError(true); });
    return () => controller.abort();
  }, [axis, grid, mapId, active]);

  const legend = useMemo(() => {
    if (mode === "détection") return [["Fond", background], ["Plastique", "#54dbbc"]];
    if (mode === "erreurs") return [["Fond correct", background], ["Plastique détecté", "#47b9a1"], ["Plastique manqué", "#f1a568"], ["Faux positif", "#f17299"]];
    const labels = new Set(grid?.points.flatMap((p) => [p[4], p[5]]) ?? []);
    labels.delete("blank");
    return [["Fond", background], ...[...labels].sort().map((label) => [material(label)[0], material(label)[2]])];
  }, [mode, grid]);

  function exportMap() {
    if (!grid) return;
    const csv = ["x_um,y_um,annotation,prediction", ...grid.points.map((p) => [p[2], p[3], p[4], p[5]].join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url; link.download = `${mapId}-predictions.csv`; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const summary = info ? [
    { icon: ScanLine, tone: "mint", label: "Points analysés", value: fmt.format(info.total), note: "Spectres sur cette carte" },
    { icon: Crosshair, tone: "blue", label: "Points classés plastique", value: fmt.format(info.plastic), note: `${percent.format(info.plastic / info.total)} de la grille` },
    { icon: Layers3, tone: "violet", label: "Polymères prédits", value: fmt.format(info.polymers), note: "Types distincts sur la carte" },
    { icon: BarChart3, tone: "amber", label: "Accuracy de détection", value: percent.format(1 - info.errors / info.total), note: `${fmt.format(info.errors)} erreurs plastique / fond` },
  ] : [];

  return <div className="studio">
    <aside className="studio-sidebar">
      <a className="studio-brand" href="/"><span className="studio-mark"><Activity size={23} strokeWidth={2.1}/></span>
        <span>MicroPlastic <b>AI</b><small>Raman Analysis Studio</small></span>
      </a>
      <nav aria-label="Navigation principale">
        {([[ "Analyse", Map ], [ "Performance", BarChart3 ], [ "Historique", Clock3 ]] as const).map(([name, Icon]) =>
          <button key={name} type="button" aria-current={section === name ? "page" : undefined} onClick={() => setSection(name)}>
            <Icon size={18}/>{name}<ChevronRight className="studio-nav-arrow" size={15}/>
          </button>
        )}
        <a className="studio-import" href="/spectre"><FlaskConical size={18}/>Spectre individuel<ExternalLink size={13}/></a>
      </nav>
      <div className="studio-sidebar-bottom">
        <a href={catalog?.source ?? "https://doi.org/10.5683/SP3/8UQQQN"} target="_blank" rel="noreferrer">
          <CircleHelp size={16}/>Source des données<ExternalLink size={12}/>
        </a>
        <span><i/>RaMPI <small>Cartes de test</small></span>
      </div>
    </aside>
    <div className="studio-workspace">
      <header className="studio-topbar">
        <span><Map size={16}/>Studio Raman<ChevronRight size={13}/><strong>{section}</strong></span>
        <span className="studio-model"><i/>PLS-DA</span>
      </header>
      <main className="studio-content">
        <div className="studio-heading">
          <div><h1>{section === "Analyse" ? "Cartographie Raman" : section === "Performance" ? "Performance des modèles" : "Historique des cartes"}</h1>
            <p>{section === "Analyse" ? "Repérez les zones plastiques et examinez leur signature spectrale."
              : section === "Performance" ? "Comparez les trois modèles sur les mêmes cartes de test."
                : "Retrouvez les cartes ouvertes depuis ce navigateur."}</p>
          </div>
          {section === "Analyse" && <button type="button" className="studio-export" disabled={!grid} onClick={exportMap}><Download size={16}/>Exporter le CSV</button>}
        </div>
        {error && <div className="studio-panel studio-message" role="alert">{error}</div>}
        {!catalog && !error && <div className="studio-panel studio-message" role="status">Chargement des données RaMPI…</div>}
        {section === "Analyse" && catalog && <>
          <div className="studio-controls">
            <label htmlFor="studio-map">Carte Raman</label>
            <div className="studio-select"><Layers3 size={16}/><select id="studio-map" value={mapId} onChange={(e) => { setGrid(null);setMapId(e.target.value); }}>
              {catalog.maps.map((entry) => <option key={entry.id} value={entry.id}>{entry.id}</option>)}
            </select><ChevronDown size={15}/></div>
            <span className="studio-scope">RaMPI · Cartes réservées au test</span>
          </div>
          <div className="studio-kpis">
            {summary.map(({ icon: Icon, tone, label, value, note }) => <article className="studio-panel studio-kpi" key={label}>
              <span className={`studio-kpi-icon ${tone}`}><Icon size={18}/></span>
              <div><span>{label}</span><strong>{value}</strong><small>{note}</small></div>
            </article>)}
          </div>
          <div className="studio-analysis">
            <section className="studio-panel studio-spatial" aria-labelledby="spatial-title">
              <div className="studio-panel-head"><div><h2 id="spatial-title">Comparaison spatiale</h2><p>Un point de la grille correspond à un spectre mesuré.</p></div><Crosshair size={19}/></div>
              <div className="studio-segment" aria-label="Mode de cartographie">
                {(["polymères", "détection", "erreurs"] as const).map((value) => <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)}>{value}</button>)}
              </div>
              {grid ? <div className="studio-maps">
                <PlotMap grid={grid} side={4} mode={mode === "erreurs" ? "détection" : mode} active={active} select={setActive}/>
                <PlotMap grid={grid} side={5} mode={mode} active={active} select={setActive}/>
              </div> : <div className="studio-message" role="status">{error ? "Carte indisponible." : "Chargement de la carte…"}</div>}
              {grid && <div className="studio-map-footer">
                <div className="studio-legend">{legend.map(([label, color]) => <span key={label}><i style={{ background: color }}/>{label}</span>)}</div>
                <span>{grid.width} × {grid.height} points</span>
              </div>}
            </section>
            <section className="studio-panel studio-inspector" aria-labelledby="spectre-title">
              <div className="studio-panel-head"><div><h2 id="spectre-title">Inspecteur de spectre</h2>
                <p>{point ? `X ${coordinate.format(point[2])} µm · Y ${coordinate.format(point[3])} µm` : "Sélectionnez un point sur la carte."}</p></div><Activity size={20}/></div>
              <div className="studio-inspector-body">
                <div className="studio-spectrum-controls"><span>Intensité relative</span>
                  <div className="studio-segment"><button type="button" aria-pressed={!processed} onClick={() => setProcessed(false)}>Mesuré</button>
                    <button type="button" aria-pressed={processed} onClick={() => setProcessed(true)}>Prétraité</button></div></div>
                {axis && curves ? <SpectrumChart axis={axis} processed={processed} values={curves.subarray(processed ? axis.length : 0, processed ? undefined : axis.length)}/>
                  : <div className="studio-spectrum studio-message" role="status">{curveError ? "Spectre indisponible." : "Chargement du spectre…"}</div>}
                <p className="studio-axis">Déplacement Raman (cm⁻¹)</p>
                {point && <div className="studio-point" aria-live="polite">
                  <div><span>Annotation RaMPI</span><strong><i style={{ background: material(point[4])[2] }}/>{material(point[4])[0]}</strong></div>
                  <div><span>Prédiction PLS-DA</span><strong><i style={{ background: material(point[5])[2] }}/>{material(point[5])[0]}</strong></div>
                </div>}
                {point && <div className={`studio-verdict ${point[4] === point[5] ? "correct" : "different"}`}>
                  {point[4] === point[5] ? <><Check size={15}/>Point correctement classé</> : <><Crosshair size={15}/>Annotation et prédiction différentes</>}
                </div>}
              </div>
            </section>
          </div>
          <footer className="studio-foot">Cartes Raman de particules déposées sur verre · Les valeurs correspondent à des points de mesure.</footer>
        </>}
        {section === "Performance" && catalog && <>
          <div className="studio-controls"><span className="studio-scope">{catalog.maps.length} cartes de test · {fmt.format(catalog.testPoints)} spectres</span>
            {published && <span className="studio-scope">Détection PLS-DA · {percent.format(published.accuracy)}</span>}</div>
          <section className="studio-panel studio-results">
            <div className="studio-panel-head"><div><h2>Comparaison des modèles</h2><p>Métriques sur les cartes réservées au test.</p></div><BarChart3 size={19}/></div>
            <div className="studio-segment">{scopes.map(([key, label]) => <button key={key} type="button" aria-pressed={scope === key} onClick={() => setScope(key)}>{label}</button>)}</div>
            <div className="studio-table"><table><thead><tr><th>Modèle</th><th>Accuracy</th><th>Précision</th><th>Rappel</th><th>F1</th><th>MCC</th></tr></thead>
              <tbody>{catalog.performance.filter((row) => row.task === scope).map((row) =>
                <tr key={row.model}><th scope="row">{row.model}{row.model === "PLS-DA" && <span className="studio-inline-tag">Principal</span>}</th>
                  {[row.accuracy, row.precision, row.recall, row.f1].map((value, i) => <td key={i}>{percent.format(value)}</td>)}<td>{row.mcc.toFixed(3)}</td></tr>
              )}</tbody></table></div>
            <p className="studio-table-note">{scope === "détection" ? "Précision, rappel et F1 pour la classe plastique." : "Précision, rappel et F1 macro sur les classes présentes dans le test."}</p>
          </section>
        </>}
        {section === "Historique" && catalog && <section className="studio-panel studio-results">
          <div className="studio-panel-head"><div><h2>Dernières consultations</h2><p>Historique enregistré sur cet appareil.</p></div><Clock3 size={19}/></div>
          {visits.length ? <div className="studio-table"><table><thead><tr><th>Carte Raman</th><th>Consultée le</th><th>Action</th></tr></thead>
            <tbody>{visits.map((visit) => <tr key={visit.id}><th scope="row">{visit.id}</th><td>{time.format(new Date(visit.at))}</td>
              <td><button className="studio-text-button" type="button" onClick={() => { if (visit.id !== mapId) setGrid(null); setMapId(visit.id);setSection("Analyse"); }}>Ouvrir<ArrowRight size={15}/></button></td></tr>)}</tbody></table></div>
            : <p className="studio-message">Aucune carte consultée.</p>}
        </section>}
      </main>
    </div>
  </div>;
}
