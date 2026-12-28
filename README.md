# Explainable Fraud Intelligence Platform

> Most fraud detection systems give analysts a score. This platform gives them a reason.

It predicts fraudulent transactions using an XGBoost model, explains each prediction with SHAP, converts those explanations into analyst-ready investigation narratives using Groq gpt-oss-120b, and logs every decision to PostgreSQL through a FastAPI service.

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.14-blue?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white">
  <img alt="XGBoost" src="https://img.shields.io/badge/XGBoost-classifier-EB5E28">
  <img alt="SHAP" src="https://img.shields.io/badge/SHAP-explainability-8A2BE2">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-audit_log-4169E1?logo=postgresql&logoColor=white">
  <img alt="MLflow" src="https://img.shields.io/badge/MLflow-experiment_tracking-0194E2?logo=mlflow&logoColor=white">
  <img alt="Status" src="https://img.shields.io/badge/status-active_development-yellow">
</p>

```
Transaction
    │
    ▼
Feature Engineering
    │
    ▼
XGBoost
    │
    ▼
SHAP
    │
    ▼
Narrative Generator (Groq gpt-oss-120b)
    │
    ▼
FastAPI
    │
    ▼
PostgreSQL Audit Log
```

📖 Every endpoint, field and error is described in [`API_REFERENCE.md`](API_REFERENCE.md).

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Key Features](#key-features)
- [Architecture](#architecture)
- [Dataset](#dataset)
- [Machine Learning Pipeline](#machine-learning-pipeline)
- [Explainability & Compliance Layer](#explainability--compliance-layer)
- [Example Prediction](#example-prediction)
- [API Endpoints](#api-endpoints)
- [Tech Stack](#tech-stack)
- [Results](#results)
- [Screenshots](#screenshots)
- [Project Structure](#project-structure)
- [Setup](#setup)
- [Run Locally](#run-locally)
- [Future Improvements](#future-improvements)
- [Lessons Learned](#lessons-learned)
- [License](#license)
- [Contact](#contact)

---

## Problem Statement

Most fraud detection systems hand analysts a single number — a probability or a binary flag. That's not enough to act on: it doesn't say *why* a transaction looks risky, and it leaves no structured record of what drove the decision when that record is needed later for review or compliance.

This platform addresses both problems by combining explainable machine learning, automated narrative generation, and audit logging into a single fraud analysis pipeline.

## Key Features

- **Explainable predictions** — every fraud score is backed by a SHAP-derived, analyst-readable explanation, not just a number.
- **Compliance-aware narratives** — LLM-generated investigation briefs paired with deterministic references to FATF Recommendations and UK POCA 2002 s.330, kept strictly separate so regulatory language is never left to the LLM.
- **Full audit logging** — every prediction is stored in PostgreSQL with its input, threshold, top SHAP factors and narrative. If it cannot be stored, no score is returned. Analyst decisions update the record, and each change is also added to a separate history table.
- **FastAPI service** — REST API with Pydantic validation and auto-generated Swagger docs.
- **MLflow experiment tracking** — every training run tracked with parameters and metrics.
- **XGBoost classifier** — 105 engineered features, with the decision threshold tuned on validation for a 3.5% fraud rate.
- **Chronological train/val/test split** — a deliberate departure from the random splits typically used on this dataset, chosen to eliminate temporal leakage.

## Architecture

```mermaid
flowchart LR
    A[Transaction Request] --> B[Feature Engineering]
    B --> C[XGBoost Model]
    C --> D[SHAP Explainer]
    D --> E[Narrative Translator + Groq gpt-oss-120b]
    E --> F[FastAPI Response]
    F --> G[(PostgreSQL Audit Log)]
```

**Flow:** a transaction comes in → features are engineered exactly as in training → the model produces a fraud probability → SHAP explains the prediction → the explanation is translated into an investigation narrative with compliance framing → FastAPI returns the full result and logs it to PostgreSQL.

## Dataset

[IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection) — approximately 590,000 real-world transaction records (~3.5% fraud rate), joined on transaction and identity tables. Chosen over the more commonly used European credit card fraud dataset because its raw fields (device type, email domain, card metadata, product category) support genuinely interpretable, analyst-relevant feature engineering rather than anonymized PCA components.

## Machine Learning Pipeline

- 105 engineered features covering transaction timing, amount ratios, email domain signals, device type, and card metadata. Feature engineering focused on creating behaviour-based signals rather than relying solely on raw transaction attributes.
- Chronological 80/10/10 split; features that require historical statistics (e.g. card-level averages, domain frequencies) are computed from the training partition only.
- XGBoost (700 trees, depth 8, learning rate 0.1) with no class weighting: `scale_pos_weight` did not improve validation PR-AUC (0.591 vs 0.606) and inflated the scores the risk tiers rely on. Trained by `ml-service/train_xgboost.py`.
- All runs tracked in MLflow (SQLite backend).

## Explainability & Compliance Layer

Raw SHAP output (`email_domain_mismatch: +0.24`, `uid_count: +0.11`) isn't something an analyst can act on. This platform translates SHAP attributions into grouped, plain-language risk factors, then passes only the positive (risk-increasing) factors to an LLM to draft a short investigation brief. The brief is checked against those factors, and a rule-based brief replaces it if it contains numbers or conclusions they do not support.

Compliance references — to FATF Recommendations 1 and 10, the UK Money Laundering Regulations 2017 and POCA 2002 s.330 — are **not** generated by the LLM. They are deterministic, pre-written Python string constants: each risk factor carries its own references, and the POCA notice is added for the HIGH and ELEVATED risk tiers. This guarantees regulatory language is consistent and never hallucinated or paraphrased.

> This is a fraud detection system with a compliance-aware narrative layer, not an AML system. It does not make legal determinations of money laundering.

## Example Prediction

```json
{
  "transaction_id": "T_12345",
  "fraud_score": 0.91,
  "risk_tier": "HIGH RISK",
  "top_risk_factors": [
    "The amount is 4.2 times this card's average past amount.",
    "The purchaser and recipient email domains differ, or only one was provided.",
    "No past transactions are on record for this card and address."
  ],
  "investigation_brief": "TODO: replace with a real generated narrative from the deployed service.",
  "model_version": "fraud_xgb_ieee"
}
```

> Illustrative only — will be replaced with a real captured response once the API is deployed.

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health check and model version |
| `POST` | `/predict` | Scores a transaction and returns fraud probability, risk tier, SHAP factors, and investigation narrative |
| `GET` | `/predictions` | Lists saved predictions, with filters and paging |
| `PATCH` | `/predictions/{transaction_id}` | Records an analyst decision |
| `GET` | `/predictions/{transaction_id}/history` | Full history of analyst decisions |
| `GET` | `/docs` | Interactive Swagger/OpenAPI documentation |

Every endpoint except `/health` and `/docs` needs an `X-API-Key` header.

Full schemas are defined via Pydantic and browsable at `/docs`.

## Tech Stack

| Category | Tools |
|---|---|
| Modeling | Python, XGBoost, scikit-learn |
| Explainability | SHAP |
| Narrative generation | Groq gpt-oss-120b, LangChain |
| API | FastAPI, Pydantic, Swagger |
| Database | PostgreSQL, SQLAlchemy |
| Experiment tracking | MLflow |
| Data processing | Pandas, NumPy |
| Tooling | Git |
| Containerization | Docker, Docker Compose |

## Results

> Populated from the locked test-set evaluation. Not edited retroactively.

| Metric | Score |
|---|---|
| PR-AUC | 0.541 |
| ROC-AUC | 0.911 |
| Precision @ threshold | 57.5% |
| Recall @ threshold | 50.4% |
| Decision threshold | 0.20 |
| Avg. `/predict` latency (with narrative) | `TODO` ms |

## Screenshots

> To be added as the project stabilizes.

- `TODO`: Swagger UI (`/docs`)
- `TODO`: SHAP beeswarm plot (global feature importance)
- `TODO`: Sample `/predict` API response
- `TODO`: PostgreSQL audit log table
- `TODO`: MLflow experiment dashboard

## Project Structure

```
fraud-platform/
├── README.md
├── API_REFERENCE.md
├── LICENSE
├── .env.example
├── docker-compose.yml
├── models/                      # model and lookup files (Git LFS)
├── frontend/                    # public demo site (Streamlit)
│   ├── app.py
│   └── samples.json             # invented sample transactions
└── ml-service/
    ├── main.py                  # API endpoints
    ├── pipeline.py              # transaction -> score -> explanation
    ├── feature_engineering.py
    ├── shap_narratives.py
    ├── sar_drafter.py
    ├── database.py
    ├── train_xgboost.py
    ├── build_lookups.py
    ├── api_test_cases/          # sample transactions
    ├── notebooks/
    ├── Dockerfile
    └── requirements.txt
```

## Setup

Requires Python 3.14 and [Git LFS](https://git-lfs.com) (the model files are stored with it).

```bash
git lfs install
git clone https://github.com/SathiyaGirider/fraud-platform.git
cd fraud-platform

python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r ml-service/requirements.txt
```

Copy `.env.example` to `.env` in the project root and fill in your own values. Never commit `.env`.

## Run Locally

With Python, using the database in `DATABASE_URL`:

```bash
cd ml-service
uvicorn main:app --reload --port 8000
```

Then open `http://localhost:8000/docs`.

With Docker, which starts its own PostgreSQL:

```bash
docker compose up --build
```

Then open `http://localhost:9999/docs`.

Tables are created on first start. A database created by an older version also needs `python run_migration_audit_columns.py` (run from `ml-service`).

## Demo Site

A small Streamlit site where anyone can score an invented transaction, see why it got that score, and record a decision. It calls the API from the server, so the API key never reaches the visitor's browser.

An **Audit trail** tab searches the saved records by transaction ID or decision, and shows each one's full history: the score, the reasons and brief saved with it, and every decision in order.

Create `frontend/.streamlit/secrets.toml` (ignored by Git) with the address and key of a running API:

```toml
API_URL = "http://localhost:9999"
API_KEY = "your-api-key"
```

Then:

```bash
cd frontend
pip install -r requirements.txt
streamlit run app.py
```

## Deployment

The API runs as a Docker image on Azure Container Apps, with the image stored in Azure Container Registry and the database on Neon. It scales to zero when idle, so the first request after a break is slower.

## Future Improvements

- Case queue for analysts, with risk-tier filtering
- Individual analyst accounts instead of one shared API key
- Automated tests on every push

## Lessons Learned

- Chronological splitting is non-negotiable for transaction data — it exposed feature engineering mistakes that a random split would have hidden.
- XGBoost beat the Random Forest clearly on validation (PR-AUC 0.606 vs 0.583), but on the later test period the gain was within chance (0.541 vs 0.533). It was chosen for about equal accuracy with roughly 15x faster explanations and a file over 100x smaller.
- SHAP computation latency was a real bottleneck; initializing `TreeExplainer` once at module load with a fixed background sample (rather than per-request) made per-prediction explanation times practical.
- Keeping compliance language deterministic — hardcoded Python constants rather than LLM output — was the single most important architectural decision for making the narrative layer trustworthy and auditable.

## License

MIT License — see [`LICENSE`](LICENSE) for details.

## Contact

**Author:** Saty (Sathiya Girider)

- GitHub: [SathiyaGirider/fraud-platform](https://github.com/SathiyaGirider/fraud-platform)
- LinkedIn: `TODO`
- Email: `TODO`
