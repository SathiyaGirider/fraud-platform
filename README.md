# Explainable Fraud Intelligence Platform

> Most fraud detection systems give analysts a score. This platform gives them a reason.

**[Try the live demo](https://explainable-fraud-intelligence.streamlit.app)** · [API reference](API_REFERENCE.md) · [Run it locally](#run-it-locally)

Send it a card transaction and it returns a fraud score, the details that raised the score, a short written brief for the analyst, and the UK anti-money-laundering rules that may apply. A person makes the decision, and every score and decision is saved.

[![The demo scoring a transaction 97.4 out of 100 and showing the reasons](docs/demo.png)](https://explainable-fraud-intelligence.streamlit.app)

*The demo uses invented transactions. If nobody has used it for a while, give it a moment to wake up.*

## How it works

```mermaid
flowchart LR
    A[Transaction] --> B[105 features]
    B --> C[XGBoost score]
    C --> D[SHAP reasons]
    D --> E[LLM brief]
    E --> F{Numbers and wording<br/>supported by the facts?}
    F -- yes --> G[Analyst decides]
    F -- no --> H[Fixed template] --> G
    G --> I[(PostgreSQL<br/>audit trail)]
```

| Part | Built with |
|---|---|
| Model and explanations | XGBoost, SHAP, scikit-learn, MLflow |
| Written brief | gpt-oss-120b on Groq, through LangChain |
| API | FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL (Neon) |
| Demo site | Streamlit |
| Hosting | Docker, Azure Container Apps, Streamlit Community Cloud |

## Results

Measured on 59,054 transactions that happened after all the training data. About 3.7% of them were fraud.

| Metric | Test set | In plain words |
|---|---|---|
| Recall | 50.4% | It catches about half of all fraud |
| Precision | 57.5% | About 6 in 10 of its warnings are really fraud |
| PR-AUC | 0.541 | Random guessing would score about 0.037 |
| ROC-AUC | 0.911 | How well it ranks fraud above normal transactions |

The decision threshold is 0.20, chosen on the validation set.

## Design decisions

**Split by time, not at random.** The model trains on the oldest 80% of transactions, is tuned on the next 10% and tested on the newest 10%. A random split would let it learn from the future. Card averages and other history features use the training part only.

**XGBoost over Random Forest.** It won on validation (PR-AUC 0.606 vs 0.583), but on the test set the gap was within chance (0.541 vs 0.533). I chose it because its explanations are about 15 times faster and its file is over 100 times smaller (4 MB instead of 492 MB).

**No class weighting.** `scale_pos_weight` lowered validation PR-AUC (0.591 vs 0.606) and inflated the scores that the risk levels depend on.

**The LLM writes, but it isn't trusted.** It only sees facts prepared by the code. Its brief is rejected if it contains a number that isn't in those facts, or conclusion words such as "suspicious" that they don't use. A fixed template then takes over, as it does when the LLM is unavailable, so scoring never depends on it.

**Legal wording is never generated.** References to the Money Laundering Regulations 2017, the Proceeds of Crime Act 2002 and the FATF Recommendations are fixed text in the code.

**No record, no score.** If a prediction can't be saved, the API returns an error instead of a score. Each analyst decision adds a line to a history table, so earlier decisions stay visible.

## Limits

- It misses about half of all fraud, so it supports an analyst and doesn't replace one.
- The dataset hides what many columns mean. The model can show that `C13` raised a score, but not what `C13` counts.
- The brief check catches invented numbers and a list of conclusion words. It can't catch every wrong sentence.
- It flags likely fraud and points to UK rules that may apply. It is not an anti-money-laundering system, and nothing here is legal advice.
- There are no automated tests yet, and all analysts share one API key.

## Run it locally

You need [Docker](https://www.docker.com) and [Git LFS](https://git-lfs.com). The model files are about 520 MB. Almost all of that is the old Random Forest, kept only so the comparison can be repeated. The API doesn't need it, so these steps skip it. On Windows, run them in Git Bash.

```bash
git lfs install
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/SathiyaGirider/fraud-platform.git
cd fraud-platform
git lfs pull --exclude="models/fraud_model.pkl"
cp .env.example .env          # then set API_KEY and POSTGRES_PASSWORD
docker compose up --build
```

`GROQ_API_KEY` is optional. Without it, briefs use the template.

Score a sample transaction:

```bash
curl -X POST http://localhost:9999/predict \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d @ml-service/api_test_cases/high_risk_fraud_case.json
```

Or open `http://localhost:9999/docs` and try it in the browser.

<details>
<summary>Run the API without Docker</summary>

Requires Python 3.14 and a PostgreSQL database, set as `DATABASE_URL` in `.env`.

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r ml-service/requirements.txt
cd ml-service
uvicorn main:app --reload --port 8000
```

Tables are created on first start. A database created by an older version also needs `python run_migration_audit_columns.py`.
</details>

<details>
<summary>Run the demo site</summary>

Create `frontend/.streamlit/secrets.toml` (ignored by Git) with the address and key of a running API:

```toml
API_URL = "http://localhost:9999"
API_KEY = "your-api-key"
```

```bash
cd frontend
pip install -r requirements.txt
streamlit run app.py
```

The site calls the API from its server, so the key never reaches the visitor's browser.
</details>

## API

| Method | Endpoint | What it does |
|---|---|---|
| `POST` | `/predict` | Scores a transaction and returns the reasons and the brief |
| `GET` | `/predictions` | Lists saved predictions, with search, filters and paging |
| `PATCH` | `/predictions/{transaction_id}` | Records an analyst decision |
| `GET` | `/predictions/{transaction_id}/history` | Every decision for one transaction, in order |
| `GET` | `/health` | Health check and model version |

Every endpoint except `/health` needs an `X-API-Key` header. Part of a real `/predict` response:

```json
{
  "fraud_score": 0.9737,
  "is_fraud": true,
  "risk_tier": { "tier": "HIGH RISK" },
  "narrative": {
    "investigation_brief": "This transaction of 150.00 is classified as HIGH RISK with a fraud score of 0.9737. The factors are counts linked to this payment card: C1 is 20, higher than 94% of past transactions; C13 is 1, a typical value; ...",
    "narrative_source": "llm"
  },
  "pipeline_latency_ms": 1417.6
}
```

All fields and errors are in [`API_REFERENCE.md`](API_REFERENCE.md).

## Project structure

```
fraud-platform/
├── frontend/                    # demo site (Streamlit)
├── models/                      # model and lookup files (Git LFS)
├── API_REFERENCE.md
├── docker-compose.yml
└── ml-service/
    ├── main.py                  # API endpoints
    ├── pipeline.py              # transaction -> score -> explanation
    ├── feature_engineering.py
    ├── shap_narratives.py       # SHAP values -> plain sentences
    ├── sar_drafter.py           # LLM brief, its check and the fixed notices
    ├── database.py
    ├── train_xgboost.py
    ├── build_lookups.py
    ├── api_test_cases/          # sample transactions
    └── notebooks/               # exploration, training and SHAP analysis
```

## Data

[IEEE-CIS Fraud Detection](https://www.kaggle.com/c/ieee-fraud-detection): about 590,000 card transactions, around 3.5% of them fraud. The data isn't included in this repository.

## What's next

- Automated tests on every push
- Separate analyst accounts instead of one shared key
- A review queue for analysts, sorted by risk level

## License

MIT, see [`LICENSE`](LICENSE).

Built by [Sathiya Girider](https://github.com/SathiyaGirider).
