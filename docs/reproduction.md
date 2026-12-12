# Reproduce and verify

Run commands from the extracted repository root. Use Python 3.12 or newer and a bundled SQLite build at least 3.37. The reference run used Windows, Python 3.12.14 and SQLite 3.53.1. The runtime uses the standard library with no third-party Python or JavaScript packages.

## Create an isolated environment

On Windows PowerShell, call the environment interpreter directly.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m src.verify
.\.venv\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1
```

On macOS or Linux, the environment interpreter is `.venv/bin/python`. Use it in the same commands after creating the environment with `python3 -m venv .venv`. Open the browser while the server runs. Report pages are part of the local project and use only local aggregate data. [Interactive report](http://127.0.0.1:8000/dashboard/)

## Replay the frozen analysis

The owner package includes the original private snapshot directory under `02-Frozen-Snapshot/fy2023-fy2024`. Copy that directory to the ignored `raw/fy2023-fy2024` location, or pass an explicit path outside the repository. Use the active environment interpreter. The output directory must be new.

```sh
python -m src.analyze --snapshot raw/fy2023-fy2024 --out replay/frozen
python -m src.verify --replay replay/frozen
```

The replay authenticates input hashes, runs SQLite and a separate Decimal pass, compares Treasury controls and writes deterministic CSV/JSON. The optional `--private-out <directory>` saves source-key lookup tables in a new directory outside the public export. Keep that directory private.

## Retrieve the latest official extract

```sh
python -m src.acquire --snapshot raw/current
python -m src.analyze --snapshot raw/current --out replay/current
```

The source request uses the same study scope and a fresh publisher vintage. An unfinished export can be polled again with `python -m src.acquire --snapshot raw/current --resume` if its saved job is still valid. An expired job needs a new output directory and fresh export request. The acquisition uses verified TLS and the platform's trust store. Supply `--ca-file <trusted-pem-file>` when the platform needs an explicit certificate bundle. Inspect controls and changed amounts before issuing refreshed conclusions.

## Reproducibility levels

| Check | What it establishes |
|---|---|
| Issued-file integrity | `python -m src.verify` checks the issued source manifest, analytical outputs and three figure hashes. It also verifies the signed bridge, distinct counts, rankings and dashboard aggregates with the public files. |
| Exact analytical replay | `python -m src.verify --replay replay/frozen` compares nine analytical and source-manifest files byte-for-byte against this release. It requires the declared input bytes. |
| Cross-environment result equivalence | Compare exact cents and key/count sets on the same snapshot, then inspect figure content and browser behavior. The reference run used Windows. Browser font metrics, image encoders and rendering can change pixels or metadata. The three issued captures retain separate SHA-256 checks. |

The dashboard uses a monthly signed aggregate cube. Reproduce the three report views by opening each tab with filters reset. Screenshots are release artifacts from Chromium at 1440 px. At narrow widths the tables can scroll within the page. [Release figures](../figures/financial-overview.png) · [Publisher control export](../results/reconciliation.csv)

## Native Power BI

Open the self-contained PBIP in Power BI Desktop on Windows; follow [native report instructions and verification limits](powerbi.md). Its embedded snapshot is identical to the issued `results/dashboard.json`. The Python verifier continues to cover the original analytical exports and web captures, not native DAX execution or the three new Desktop captures.
