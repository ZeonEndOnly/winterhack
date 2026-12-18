# GRID DNA: smart meter peak intelligence

**Who it is for:** a distribution utility's demand-side planner who has to decide, before the
evening peak, *which group of consumers to approach first* to bring the peak down.

**The one decision it supports:** "Which consumer segment should get a time-of-day offer first,
and roughly how much peak would that relieve?" The home page answers that in one line, with the
evidence, the data source and its age, and an honest confidence level.

## How it works

```
 raw meter data ──► [A] Data & Fingerprints ──► artifacts/a_* ──► [B] Peak, Anomaly & Actions ──► artifacts/b_*
                                                     │                                             │
                                                     └────────────► [C] Dashboard ◄────────────────┘
                                                                     (calls B's simulate() live)
```

| Module | What it does | Run alone |
|---|---|---|
| `contracts/` | Shared contract: config, schemas, validator, mock artifact generator | `python contracts/make_mock_artifacts.py && python contracts/validate.py artifacts/` |
| `module_a/` | Load raw tables (column names mapped in `raw_columns.yaml`), clean with quality flags (never deletes or zero-fills), detect cumulative registers and resets, check against register reads, build fingerprint features, K-Means segments with plain-language labels, segment profiles | `python module_a/run_a.py --data data/` |
| `module_b/` | Group load curves, detected peak windows, Peak Contribution Share, Peak Relief Potential Score, the energy-conserving `simulate()`, 5/10/15% sensitivity, anomaly screens joined to meter events (always "requires review"), rule-based recommendations | `python module_b/run_b.py` |
| `module_c/` | Streamlit app: Executive overview, Consumer fingerprints, Peak intelligence, Peak Relief Simulator, Action centre. One data-access layer; every page survives a missing file | `streamlit run module_c/streamlit_app.py` |

## Run it (one command)

```bash
pip install -r requirements.txt
python run_pipeline.py --mock        # try the app on mock artifacts, no data needed
python run_pipeline.py --fake-raw    # generate messy synthetic raw data, run A -> B -> app
python run_pipeline.py               # real hackathon tables placed in data/
pytest                               # 59 tests: cleaning rules, simulator, contract, every page
```

Put the raw tables in `data/` as `meter_load_survey`, `meter_registers`, `meter_events`,
`meter_power_fail_events`, `consumer_billing`, `consumer_details` (`.csv`, `.csv.gz`, `.parquet` or `.xlsx`).
If a column has a different name, add it to `module_a/raw_columns.yaml`; no code change needed.

## Honesty built in

* Every page shows which data it is using, who produced it and how old it is. Mock data is labelled in red.
* Peak Contribution Share is a share of energy, not a causal claim.
* Simulator results always carry "Scenario estimate, not verified savings", and energy is conserved exactly (tested).
* Anomalies are statistical screens marked "requires review". The code never calls anything theft or a fault.
* No INR figure is shown unless tariff data supports it.
* Meter IDs stay masked; raw data and artifacts are git-ignored.

## Built vs planned

| Item | Status |
|---|---|
| Contract, validator, mock generator | Built, tested |
| Module A cleaning, features, segmentation | Built, tested on synthetic raw data; **column mapping must be confirmed on the real tables** |
| Module B peak, PCS, PRPS, simulator, anomalies, recommendations | Built, tested |
| Module C five-page dashboard + `run_pipeline.py` | Built, tested (each page with mock data and with files missing) |
| AWS deployment (required by Winter Hacks) | **Not built yet** |
| Bedrock wording layer with Guardrail | **Not built yet** |
| Demo video, write-up, architecture diagram | Not started |

## Tech

Python 3.10+, pandas, pyarrow, scikit-learn, Streamlit, Plotly, PyYAML, pytest.
