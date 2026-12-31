"use client";

import { useEffect, useState } from "react";
import { Activity, BarChart3, ExternalLink, FlaskConical } from "lucide-react";
import { loadCurves, SpectrumChart } from "./studio-chart";

type Sample = { id: string; library: string; reference: string; prediction: string };
type Metrics = { accuracy: number; precision: number; recall: number; f1: number };
type Result = { total: number; classes: string[]; matrice_confusion: number[][]; scores: Metrics };
type ExternalReport = {
  entries: Sample[]; axis: number[]; totalArchive: number; source: string;
  exclusions: Record<string, number>; subsets: Record<string, Result>;
};
const format = new Intl.NumberFormat("fr-FR", { style: "percent", maximumFractionDigits: 1 });
const labels: Record<string, string> = {
  polyethylene: "PE", polypropylene: "PP", polystyrene: "PS", "polyethylene terephthalate": "PET",
  "poly (methyl methacrylate)": "PMMA", "acrylonitrile butadiene styrene": "ABS",
  polycarbonate: "PC", polyoxymethylene: "POM", polytetrafluoroethylene: "PTFE",
  polyurethane: "PU", "polyvinyl chloride": "PVC", nylon: "PA",
};
const label = (value: string) => labels[value] ?? value;
const metrics = [
  ["accuracy", "Accuracy"], ["precision", "Précision macro"], ["recall", "Rappel macro"], ["f1", "F1 macro"],
] as const;

export function ExternalLab() {
  const [report, setReport] = useState<ExternalReport | null>(null);
  const [scope, setScope] = useState("Ensemble");
  const [active, setActive] = useState(0);
  const [processed, setProcessed] = useState(false);
  const [onlyErrors, setOnlyErrors] = useState(false);
  const [curves, setCurves] = useState<Float32Array | null>(null);
  const [error, setError] = useState("");
  const [curveError, setCurveError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/external/rapport.json", { signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error();
      setReport(await response.json());
    }).catch(() => {
      if (!controller.signal.aborted) setError("Rapport externe indisponible. Lancez la commande d’évaluation indiquée dans le README.");
    });
    return () => controller.abort();
  }, []);

  const axis = report?.axis;
  useEffect(() => {
    if (!axis) return;
    const controller = new AbortController();
    setCurves(null);
    setCurveError(false);
    loadCurves("/external/spectres.bin", axis.length, active, controller.signal).then((values) => {
      if (!controller.signal.aborted) setCurves(values);
    }).catch(() => { if (!controller.signal.aborted) setCurveError(true); });
    return () => controller.abort();
  }, [active, axis]);

  if (!report || !axis) return <div className="studio-panel studio-message" role={error ? "alert" : "status"}>
    {error || "Chargement de l’évaluation externe…"}
  </div>;
  const result = report.subsets[scope];
  const qualityLimit = report.totalArchive - report.entries.length;
  const sample = report.entries[active];
  const samples = report.entries.map((entry, index) => ({ ...entry, index }))
    .filter((entry) => scope === "Ensemble" || entry.library === scope);
  const visible = onlyErrors ? samples.filter((entry) => entry.reference !== entry.prediction) : samples;
  const rows = result.classes.map((name, i) => ({ name, i }))
    .filter(({ i }) => result.matrice_confusion[i].some((count) => count > 0));
  const columns = result.classes.map((name, i) => ({ name, i }))
    .filter(({ i }) => rows.some((row) => row.i === i || result.matrice_confusion[row.i][i] > 0));
  return <>
    <div className="studio-controls">
      <label htmlFor="external-library">Bibliothèque</label>
      <div className="studio-select external-select"><FlaskConical size={16}/><select id="external-library" value={scope}
        onChange={(event) => {
          const next = event.target.value;
          setScope(next);
          setActive(report.entries.findIndex((entry) => next === "Ensemble" || entry.library === next));
        }}>
        {Object.keys(report.subsets).map((name) => <option key={name} value={name}>{name}</option>)}
      </select></div>
      <span className="studio-scope">{result.total} spectres évalués</span>
      <a className="studio-text-button" href={report.source} target="_blank" rel="noreferrer">Source SLoPP <ExternalLink size={13}/></a>
    </div>
    <div className="studio-kpis">{metrics.map(([key, title]) =>
      <article className="studio-panel studio-kpi" key={key}><span className="studio-kpi-icon mint"><BarChart3 size={18}/></span>
        <div><span>{title}</span><strong>{format.format(result.scores[key])}</strong></div>
      </article>
    )}</div>
    <p className="studio-external-note">
      Le PLS-DA entraîné sur RaMPI identifie les polymères de {report.entries.length} spectres sur {report.totalArchive}.
      Les {qualityLimit} autres spectres sont écartés selon la compatibilité des classes et le rapprochement avec l’inventaire.
    </p>
    <div className="studio-external-grid">
      <section className="studio-panel studio-results" aria-labelledby="external-matrix-title">
        <div className="studio-panel-head"><div><h2 id="external-matrix-title">Matrice de confusion</h2>
          <p>Annotations en lignes, prédictions en colonnes.</p></div><BarChart3 size={19}/></div>
        <div className="studio-table external-matrix"><table><thead><tr><th>Polymère réel</th>
          {columns.map(({ name }) => <th scope="col" key={name}>{label(name)}</th>)}<th>Effectif</th>
        </tr></thead><tbody>{rows.map(({ name, i }) =>
          <tr key={name}><th scope="row">{label(name)}</th>{columns.map(({ name: predicted, i: j }) => {
            const count = result.matrice_confusion[i][j];
            return <td className={count ? (i === j ? "external-correct" : "external-error") : undefined} key={predicted}>{count}</td>;
          })}<td>{result.matrice_confusion[i].reduce((sum, count) => sum + count, 0)}</td></tr>
        )}</tbody></table></div>
        <p className="studio-table-note">Les prédictions vers d’autres polymères figurent dans des colonnes distinctes.</p>
      </section>
      <section className="studio-panel studio-inspector" aria-labelledby="external-spectrum-title">
        <div className="studio-panel-head"><div><h2 id="external-spectrum-title">Spectre sélectionné</h2>
          <p>{sample.id} · {sample.library}</p></div><Activity size={19}/></div>
        <div className="studio-inspector-body">
          <div className="studio-spectrum-controls"><span>Intensité relative</span><div className="studio-segment">
            <button type="button" aria-pressed={!processed} onClick={() => setProcessed(false)}>Mesuré</button>
            <button type="button" aria-pressed={processed} onClick={() => setProcessed(true)}>Prétraité</button>
          </div></div>
          {curves ? <SpectrumChart axis={axis} processed={processed} values={curves.subarray(processed ? axis.length : 0, processed ? undefined : axis.length)}/>
            : <div className="studio-spectrum studio-message" role="status">{curveError ? "Spectre indisponible." : "Chargement du spectre…"}</div>}
          <p className="studio-axis">Déplacement Raman (cm⁻¹)</p>
          <div className="studio-point" aria-live="polite"><div><span>Annotation</span><strong>{label(sample.reference)}</strong></div>
            <div><span>Prédiction PLS-DA</span><strong>{label(sample.prediction)}</strong></div></div>
        </div>
      </section>
    </div>
    <section className="studio-panel studio-results studio-external-samples">
      <div className="studio-panel-head"><div><h2>Spectres évalués</h2><p>Sélectionnez un spectre pour lire sa courbe.</p></div>
        <label className="studio-external-filter"><input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)}/>Erreurs uniquement</label></div>
      <div className="studio-table external-sample-table"><table>
        <thead><tr><th>Spectre</th><th>Bibliothèque</th><th>Annotation</th><th>Prédiction</th></tr></thead>
        <tbody>{visible.map((entry) => <tr key={entry.index}>
          <th scope="row"><button className="studio-text-button" type="button" aria-pressed={entry.index === active} onClick={() => setActive(entry.index)}>{entry.id}</button></th>
          <td>{entry.library}</td><td>{label(entry.reference)}</td>
          <td className={entry.reference !== entry.prediction ? "external-error" : undefined}>{label(entry.prediction)}</td>
        </tr>)}</tbody>
      </table>{!visible.length && <p className="studio-message">Aucune erreur dans cette sélection.</p>}</div>
    </section>
  </>;
}
