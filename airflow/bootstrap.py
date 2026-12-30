"""Installer et démarrer Airflow localement avec ses fichiers sur le disque du projet."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote


AIRFLOW_VERSION = "3.1.3"
WORKSPACE = Path("/workspace")


def install(environment: Path, requirements: list[str], fingerprint: str, *, reuse_base: bool = False) -> None:
    stamp_path = environment / ".installed"
    if stamp_path.is_file() and stamp_path.read_text(encoding="utf-8") == fingerprint:
        return

    options = ["--system-site-packages"] if reuse_base else []
    subprocess.run([sys.executable, "-m", "venv", "--copies", *options, str(environment)], check=True)
    subprocess.run(
        [str(environment / "bin/python"), "-m", "pip", "install", "--disable-pip-version-check",
         "--no-cache-dir", "--no-compile", *requirements],
        check=True,
    )
    stamp_path.write_text(fingerprint, encoding="utf-8")


def main() -> None:
    settings = os.environ
    home = Path(settings["AIRFLOW_HOME"])
    temporary = home / "tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    settings["TMPDIR"] = str(temporary)

    python_version = f"{sys.version_info.major}.{sys.version_info.minor}"
    constraints = (
        f"https://raw.githubusercontent.com/apache/airflow/constraints-{AIRFLOW_VERSION}"
        f"/constraints-{python_version}.txt"
    )
    airflow_environment = home / "venvs/airflow"
    install(
        airflow_environment,
        [f"apache-airflow[postgres]=={AIRFLOW_VERSION}", "--constraint", constraints],
        f"{AIRFLOW_VERSION}/{python_version}",
    )

    requirements = WORKSPACE / "requirements-mlflow.txt"
    dependency_hash = sha256(requirements.read_bytes() + (WORKSPACE / "requirements.txt").read_bytes())
    pipeline_environment = home / "venvs/pipeline"
    install(
        pipeline_environment, ["-r", str(requirements)],
        f"{python_version}/{dependency_hash.hexdigest()}", reuse_base=True,
    )

    user = quote(settings["POSTGRES_USER"], safe="")
    password = quote(settings["POSTGRES_PASSWORD"], safe="")
    settings["AIRFLOW__DATABASE__SQL_ALCHEMY_CONN"] = f"postgresql+psycopg2://{user}:{password}@postgres:5432/airflow"
    airflow = airflow_environment / "bin/airflow"
    settings["PATH"] = f"{airflow.parent}{os.pathsep}{settings['PATH']}"
    os.execv(str(airflow), [str(airflow), *(sys.argv[1:] or ["standalone"])])


if __name__ == "__main__":
    main()
