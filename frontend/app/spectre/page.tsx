"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, ArrowDown, ArrowRight, ChevronRight, CloudUpload, FileText, FlaskConical, History, LoaderCircle, ScanLine, X } from "lucide-react";
import { Chart, type Spectrum } from "../chart";

type Prediction = { id: number; filename: string; material: string; model_version: number; created_at: string };
type Result = Prediction & { spectrum?: Spectrum };
const materials: Record<string, string> = { PE: "Polyéthylène", PP: "Polypropylène", PS: "Polystyrène", PET: "Polyéthylène téréphtalate" };
const pageSize = 8;
const date = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" });

export default function Dashboard() {
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [health, setHealth] = useState<number | null | undefined>();
  const [history, setHistory] = useState<Prediction[]>([]);
  const [historyState, setHistoryState] = useState("loading");
  const [more, setMore] = useState(false);
  const [section, setSection] = useState("analyse");
  const fileInput = useRef<HTMLInputElement>(null);
  const submitLock = useRef(false);
  const sequence = useRef(0);

  const loadHistory = useCallback(async (before?: number) => {
    const request = ++sequence.current;
    setHistoryState("loading");
    try {
      const response = await fetch(`/backend/predictions?limit=${pageSize}${before ? `&before_id=${before}` : ""}`, { cache: "no-store" });
      if (!response.ok) throw new Error();
      const rows: Prediction[] = await response.json();
      if (request !== sequence.current) return;
      setHistory((previous) => before ? [...previous, ...rows] : rows);
      setMore(rows.length === pageSize);
      setHistoryState("ready");
    } catch {
      if (request === sequence.current) setHistoryState("error");
    }
  }, []);
  useEffect(() => {
    fetch("/backend/health", { cache: "no-store" }).then(async (response) => {
      setHealth(response.ok ? (await response.json()).model_version : null);
    }).catch(() => setHealth(null));
    void loadHistory();
  }, [loadHistory]);

  function select(next?: File) {
    if (!next || submitLock.current) return;
    setError(""); setResult(null); setFile(null);
    if (!/\.(txt|csv)$/i.test(next.name)) { setError("Choisissez un fichier TXT ou CSV."); return; }
    if (next.size > 1024 * 1024) { setError("Le fichier dépasse la limite de 1 Mio."); return; }
    setFile(next);
  }

  async function analyse() {
    if (!file || submitLock.current) return;
    submitLock.current = true; setBusy(true); setError(""); setResult(null);
    const body = new FormData();
    body.append("file", file);
    try {
      const response = await fetch("/backend/predict?include_spectrum=true", { method: "POST", body });
      const data = await response.json().catch(() => null);
      if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "Le service de prédiction est indisponible.");
      setResult(data); setHealth(data.model_version);
      void loadHistory();
    } catch (failure) {
      setError(failure instanceof Error && failure.message !== "Failed to fetch" ? failure.message : "Impossible de joindre l’API.");
    } finally {
      submitLock.current = false; setBusy(false);
    }
  }

  return <div className="shell">
    <aside className="sidebar">
      <a className="brand" href="#analyse" onClick={() => setSection("analyse")}><span className="brand-icon"><Activity size={23}/></span><span>MicroPlastic <b>AI</b></span></a>
      <nav aria-label="Navigation principale">
        <a href="/"><Activity size={18}/>Cartographie <ChevronRight className="nav-arrow" size={15}/></a>
        <a href="#analyse" className={section === "analyse" ? "active" : ""} onClick={() => setSection("analyse")}><ScanLine size={18}/>Analyse <ChevronRight className="nav-arrow" size={15}/></a>
        <a href="#historique" className={section === "historique" ? "active" : ""} onClick={() => setSection("historique")}><History size={18}/>Historique <ChevronRight className="nav-arrow" size={15}/></a>
      </nav>
      <div className="sidebar-status"><span className={health ? "online" : ""}/>{health ? "API connectée" : health === null ? "API indisponible" : "Connexion à l’API"}</div>
    </aside>
    <main className="workspace" id="analyse">
      <header className="page-heading">
        <div><h1>Analyse Raman</h1><p>Importez un spectre pour identifier son matériau.</p></div>
        {health && <span className="chip"><span className="dot"/>Modèle v{health}</span>}
      </header>
      <section className="card upload-card" aria-labelledby="upload-title">
        <div className="card-heading"><h2 id="upload-title">Importer un spectre</h2></div>
        <input ref={fileInput} type="file" accept=".txt,.csv" aria-label="Fichier Raman" className="sr-only" tabIndex={-1}
          onChange={(event) => { select(event.target.files?.[0]); event.target.value = ""; }} />
        <div className={`upload-row ${drag ? "drag" : ""}`} onDragOver={(e) => {e.preventDefault(); if (!busy) setDrag(true);}}
          onDragLeave={() => setDrag(false)} onDrop={(e) => {e.preventDefault(); setDrag(false); select(e.dataTransfer.files[0]);}}>
          <span className="upload-icon">{file ? <FileText size={22}/> : <CloudUpload size={23}/>}</span>
          <div className="upload-name"><strong>{file?.name ?? "Glissez votre fichier ici"}</strong>
            <span>{file ? `${Math.max(1, Math.round(file.size / 1024))} Ko · prêt à analyser` : "TXT ou CSV · 1 Mio maximum"}</span>
          </div>
          <div className="upload-actions">
            {file && <button className="icon-button" aria-label="Retirer le fichier" disabled={busy} onClick={() => {setFile(null); setResult(null); setError("");}}><X size={17}/></button>}
            <button className="secondary" disabled={busy} onClick={() => fileInput.current?.click()}>{file ? "Remplacer" : "Choisir un fichier"}</button>
            <button className="primary" disabled={!file || busy} onClick={() => void analyse()}>
              {busy ? <><LoaderCircle className="spin" size={17}/>Analyse en cours</> : <>Analyser <ArrowRight size={17}/></>}
            </button>
          </div>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
      </section>
      <div className="analysis-grid">
        <Chart key={result?.id ?? "example"} spectrum={result?.spectrum}/>
        <section className="card result-card" aria-labelledby="result-title" aria-live="polite">
          <div className="card-heading"><h2 id="result-title">Résultat de l’analyse</h2><FlaskConical size={19}/></div>
          {result ? <div className="result-body">
            <div className="result-class">{result.material}</div><strong>{materials[result.material] ?? result.material}</strong>
            <dl><div><dt>Modèle</dt><dd>Version {result.model_version}</dd></div><div><dt>Analysé le</dt><dd>{date.format(new Date(result.created_at))}</dd></div></dl>
          </div> : <div className="result-empty">
            <span><Activity size={25}/></span><strong>{busy ? "Analyse en cours" : "En attente d’un spectre"}</strong>
            <p>{busy ? "Le modèle examine les intensités du fichier." : "Lancez une analyse pour voir le matériau prédit."}</p>
          </div>}
          <p className="result-note">Pour identifier un microplastique, il faut aussi mesurer la taille de la particule.</p>
        </section>
      </div>
      <section className="card history-card" id="historique" aria-labelledby="history-title">
        <div className="card-heading"><h2 id="history-title">Historique des analyses</h2><History size={19}/></div>
        {history.length > 0 && <div className="table-wrap"><table>
          <thead><tr><th>Fichier</th><th>Matériau</th><th>Modèle</th><th>Date et heure</th></tr></thead>
          <tbody>{history.map((row) => <tr key={row.id}><td><FileText size={15}/><span>{row.filename}</span></td><td><span className="material">{row.material}</span></td><td>v{row.model_version}</td><td>{date.format(new Date(row.created_at))}</td></tr>)}</tbody>
        </table></div>}
        {historyState === "error" && <div className="history-message" role="status">Historique indisponible. <button className="secondary" onClick={() => void loadHistory()}>Réessayer</button></div>}
        {!history.length && historyState !== "error" && <div className="history-message">{historyState === "loading" ? "Chargement…" : "Aucune prédiction enregistrée."}</div>}
        {more && historyState === "ready" && <div className="history-footer"><button className="secondary" onClick={() => void loadHistory(history.at(-1)?.id)}>Voir plus <ArrowDown size={15}/></button></div>}
      </section>
    </main>
  </div>;
}
