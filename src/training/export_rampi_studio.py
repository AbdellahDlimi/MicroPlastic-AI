"""Exporter les évaluations et spectres de test utilisés par le studio RaMPI."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from renishawWiRE import WDFReader

from .train_rampi import DEFAULT_DATA, DEFAULT_OUTPUT, GRID, interpolate, representation


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                    encoding="utf-8")


def export(data_dir: Path, evaluation_dir: Path, output: Path):
    report = json.loads((evaluation_dir / "rapport.json").read_text(encoding="utf-8"))
    points = pd.read_csv(evaluation_dir / "predictions_test.csv")
    if sorted(points["carte"].unique()) != sorted(report["cartes_test"]):
        raise ValueError("Le rapport et les prédictions ne couvrent pas les mêmes cartes.")
    performance = [
        {"model": model, "task": task, **result["scores"]}
        for model, tasks in report["comparaison"].items()
        for task, result in tasks.items()
    ]
    derivative = report["détection"]["configuration"]["dérivée"]
    output.mkdir(parents=True, exist_ok=True)
    maps = []
    for name, frame in points.groupby("carte", sort=True):
        reader = WDFReader(str(data_dir / "maps" / f"{name}.wdf"))
        try:
            if (
                len(frame) != len(reader.xpos)
                or not np.allclose(frame["x_um"], reader.xpos)
                or not np.allclose(frame["y_um"], reader.ypos)
            ):
                raise ValueError(f"Les coordonnées ne correspondent pas à {name}.")
            axis = np.asarray(reader.xdata)
            raw = interpolate(reader.spectra.reshape(-1, axis.size), axis, GRID)
            xs, columns = np.unique(np.round(reader.xpos, 3), return_inverse=True)
            ys, rows = np.unique(np.round(reader.ypos, 3), return_inverse=True)
        finally:
            reader.close()
        if len(xs) * len(ys) != len(frame) or len(set(zip(columns, rows))) != len(frame):
            raise ValueError(f"La grille de {name} n'est pas rectangulaire.")
        predicted = frame["prediction"].ne("blank")
        actual = frame["reference"].ne("blank")
        maps.append({
            "id": name,
            "total": len(frame),
            "plastic": int(predicted.sum()),
            "polymers": int(frame.loc[predicted, "prediction"].nunique()),
            "errors": int((actual != predicted).sum()),
        })
        payload = [
            [int(col), int(row), round(float(x), 2), round(float(y), 2), reference, prediction]
            for col, row, x, y, reference, prediction in zip(
                columns, rows, frame["x_um"], frame["y_um"], frame["reference"], frame["prediction"],
            )
        ]
        write_json(output / f"{name}.json", {"width": len(xs), "height": len(ys), "points": payload})
        curves = np.stack((raw, representation(raw, derivative)), axis=1)
        curves.astype("<f4").tofile(output / f"{name}.bin")
    write_json(output / "index.json", {
        "maps": maps, "performance": performance, "axis": GRID.tolist(), "derivative": derivative,
        "testPoints": report["spectres_test"], "source": report["source"],
    })
    print(f"{len(maps)} cartes exportées dans {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--evaluation", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--output", type=Path, default=Path("frontend/public/rampi"))
    args = parser.parse_args()
    export(args.data, args.evaluation, args.output)


if __name__ == "__main__":
    main()
