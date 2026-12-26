# API Reference: Fraud Intelligence Platform Backend

> **Audience:** Frontend Engineers, API Consumers, System Integrators  
> **Source of Truth:** Extracted directly from `ml-service/main.py`, `ml-service/database.py`, `ml-service/pipeline.py`, `ml-service/shap_narratives.py`, and `ml-service/sar_drafter.py`.

---

## 1. Global Service Configuration & Behaviors

### 1.1 Base URLs

| Environment | Base URL | Notes |
|---|---|---|
| **Local Development (Direct)** | `http://localhost:8000` | Standard FastAPI / Uvicorn default port |
| **Local Development (Docker)** | `http://localhost:9999` | Configured in `docker-compose.yml` (`PORT=9999`) |
| **Deployed Production** | Configurable via environment variable (e.g., `VITE_API_BASE_URL` or `NEXT_PUBLIC_API_URL`) | Service binds to `0.0.0.0:$PORT` |

Interactive OpenAPI documentation is available by default at `/docs` (Swagger UI) and `/redoc` (ReDoc).

---

### 1.2 Global Behaviors & Frontend Notes

1. **CORS (Cross-Origin Resource Sharing):**
   > [!NOTE]
   > `CORSMiddleware` is configured in `main.py` with:
   > ```python
   > allow_origins=ALLOWED_ORIGINS  # comma-separated ALLOWED_ORIGINS env variable; empty = no browser access
   > allow_methods=["GET", "POST", "PATCH"]
   > allow_headers=["Content-Type", "X-API-Key"]
   > ```

2. **Audit Architecture (Append-Only Status History):**
   - Status updates are **never overwritten in place**.
   - The **`status_history`** table serves as the append-only source of truth. Every triage action (including reopening a case to `"pending"`) writes a new immutable audit record with an optional analyst `note`.
   - The **`prediction_log`** table maintains denormalized columns (`status`, `analyst_id`, `action_timestamp`) as a convenience cache representing the "current state", ensuring existing list/filter queries (`GET /predictions`) remain fast without joins.

3. **Authentication & Authorization:**
   - Every endpoint except `GET /health` needs the header `X-API-Key: <key>` (the service's `API_KEY`). A missing or wrong key returns **HTTP 401**.
   - The key is shared: it does not identify the analyst. `analyst_id` is supplied by the caller and is not verified.

4. **Standard Error Formats:**
   - **HTTP 422 Unprocessable Entity** (FastAPI / Pydantic schema validation failures):
     ```json
     {
       "detail": [
         {
           "loc": ["body", "status"],
           "msg": "Input should be 'pending', 'confirmed_fraud', 'false_positive' or 'escalated'",
           "type": "literal_error"
         }
       ]
     }
     ```
     `POST /predict` also returns 422 (`number_out_of_range`) for any number that is infinite or beyond ±1e15.
   - **HTTP 404 Not Found** (e.g., transaction does not exist):
     ```json
     {
       "detail": "Transaction not found"
     }
     ```
   - **HTTP 503 Service Unavailable** (`POST /predict` only): the prediction could not be written to the audit log, so no score is returned.
   - **HTTP 500 Internal Server Error** (uncaught pipeline exceptions). Details are written to the server log only:
     ```json
     {
       "detail": "Prediction failed. Please try again."
     }
     ```

5. **Response Discrepancies Between Endpoints:**
   > [!IMPORTANT]
   > Pay close attention to structural differences between `POST /predict` and `GET /predictions`:
   > - **`risk_tier`**: In `POST /predict`, this is an **object** (`{ tier, action, color_code }`). In `GET /predictions`, it is a **string** (e.g., `"HIGH RISK"`).
   > - **`top_shap`**: In `POST /predict`, this is **grouped by risk category** (`List[RiskGroup]`) and contains only positive-impact features. In `GET /predictions`, it is a **flat list** of the top 5 individual feature contributions (`List[FeatureDict]`).
   > - **`narrative.llm_model`**: Excluded from `POST /predict` (filtered by Pydantic response model), but included in `GET /predictions` (read straight from raw JSON in the database).

---

## 2. Endpoints Summary

| Method | Path | Summary / Purpose | Auth |
|---|---|---|---|
| `GET` | [`/health`](#31-get-health) | Health check returning status, model ID, MLflow run ID, uptime, and timestamp | None |
| `POST` | [`/predict`](#32-post-predict) | Scores a transaction, explains SHAP features, generates an LLM SAR brief, and logs to PostgreSQL | `X-API-Key` |
| `PATCH` | [`/predictions/{transaction_id}`](#33-patch-predictionstransaction_id) | Appends a new triage entry to `status_history` and updates current status cache in `prediction_log` | `X-API-Key` |
| `GET` | [`/predictions/{transaction_id}/history`](#34-get-predictionstransaction_idhistory) | Returns chronological audit timeline (`status_history` rows) for a transaction | `X-API-Key` |
| `GET` | [`/predictions`](#35-get-predictions) | Returns paginated, searchable prediction audit logs ordered by newest first | `X-API-Key` |

---

## 3. Endpoint Specifications

### 3.1 `GET /health`

**Purpose:** Health check returning backend status, model identifier, MLflow experiment run ID, uptime, and server UTC timestamp.

#### Request
- **Headers:** None required
- **Query Parameters:** None
- **Body:** None

#### Response (`200 OK`)
```json
{
  "status": "healthy",
  "model_version": "fraud_xgb_ieee",
  "mlflow_run_id": "6f2d87fa311442c3ab0d395e91f35ae9",
  "uptime_seconds": 1420,
  "timestamp": "2026-10-02T06:44:29.123456+00:00"
}
```

#### Response Fields

| Field | Type | Description | Example / Values |
|---|---|---|---|
| `status` | `string` | Service operational health status | `"healthy"` |
| `model_version` | `string` | Internal identifier for active model artifact | `"fraud_xgb_ieee"` |
| `mlflow_run_id` | `string` | MLflow tracking run ID used to train/log the model | `"6f2d87fa311442c3ab0d395e91f35ae9"` |
| `uptime_seconds` | `integer` | Seconds elapsed since server startup | `1420` |
| `timestamp` | `string` (ISO 8601) | Current server time in UTC | `"2026-10-02T06:44:29.123456+00:00"` |

---

### 3.2 `POST /predict`

**Purpose:** Executes the full ML inference pipeline: preprocesses transaction attributes, generates fraud probability via XGBoost, computes SHAP feature attributions, drafts a compliance-framed investigation narrative via Groq LLM (optional), logs the audit record to PostgreSQL, and returns the structured evaluation.

#### Request Headers
- `Content-Type: application/json`

#### Request Body Schema (`TransactionRequest`)

##### Required Core Fields
| Field | Type | Validation / Constraints | Description |
|---|---|---|---|
| `TransactionID` | `integer` | Required | Unique transaction identifier (e.g. `3518517`) |
| `TransactionDT` | `integer` | Required | Timedelta from reference date in seconds |
| `TransactionAmt` | `float` | Required, `gt=0` | Transaction monetary amount (must be strictly > 0) |
| `ProductCD` | `string` | Required | Product category code (e.g. `"W"`, `"C"`, `"H"`, `"R"`, `"S"`) |
| `card1` | `integer` | Required | Primary payment card identifier hash |

##### Optional Card & Location Metadata
| Field | Type | Default | Description |
|---|---|---|---|
| `card2` | `float` \| `null` | `null` | Card secondary identifier |
| `card3` | `float` \| `null` | `null` | Card issuing bank country/type code |
| `card4` | `string` \| `null` | `null` | Card network (e.g. `"visa"`, `"mastercard"`, `"discover"`, `"american express"`) |
| `card5` | `float` \| `null` | `null` | Card category code |
| `card6` | `string` \| `null` | `null` | Card type (e.g. `"debit"`, `"credit"`, `"debit or credit"`, `"charge card"`) |
| `addr1` | `float` \| `null` | `null` | Billing region / zip code proxy |
| `addr2` | `float` \| `null` | `null` | Billing country code |
| `dist1` | `float` \| `null` | `null` | Distance metric 1 (e.g., billing to shipping address distance) |
| `dist2` | `float` \| `null` | `null` | Distance metric 2 |
| `P_emaildomain` | `string` \| `null` | `null` | Purchaser email domain (e.g. `"gmail.com"`, `"yahoo.com"`) |
| `R_emaildomain` | `string` \| `null` | `null` | Recipient email domain |
| `DeviceType` | `string` \| `null` | `null` | Client device form-factor (e.g. `"desktop"`, `"mobile"`) |

##### Optional Behavioral Counts & Velocities (`C1` - `C14`)
| Fields | Type | Default | Description |
|---|---|---|---|
| `C1` to `C14` | `float` \| `null` | `null` | Counting/velocity metrics (e.g. number of addresses associated with payment card) |

##### Optional Timedeltas (`D1` - `D15`)
| Fields | Type | Default | Description |
|---|---|---|---|
| `D1` to `D15` | `float` \| `null` | `null` | Timedeltas (e.g. days since previous transaction or card registration) |

##### Optional Match Flags (`M1` - `M9`)
| Fields | Type | Default | Description |
|---|---|---|---|
| `M1`, `M2`, `M3`, `M5`, `M6`, `M7`, `M8`, `M9` | `string` \| `null` | `null` | Match indicators (typically `"T"` or `"F"`) |
| `M4` | `string` \| `null` | `null` | Match indicator (e.g. `"M0"`, `"M1"`, `"M2"`) |

##### Optional Identity Fields (`id_01` - `id_38`)
| Fields | Type | Default | Description |
|---|---|---|---|
| `id_01` to `id_11`, `id_13`, `id_14`, `id_17` to `id_22`, `id_24` to `id_26`, `id_32` | `float` \| `null` | `null` | Identity numeric signals |
| `id_12`, `id_15`, `id_16`, `id_23`, `id_27` to `id_31`, `id_33` to `id_38` | `string` \| `null` | `null` | Identity categorical signals (frequency encoded in pipeline) |

##### Pipeline Control Flags
| Field | Type | Default | Description |
|---|---|---|---|
| `generate_narrative` | `boolean` | `true` | When `true`, calls Groq (`openai/gpt-oss-120b`) to draft an investigation narrative. When `false`, skips LLM generation (resulting in `narrative: null`) for lower latency. If Groq does not answer, the request takes about 30 seconds at most and uses the rule-based brief. |

---

#### Response Schema (`200 OK` - `PredictionResponse`)

```json
{
  "transaction_id": 3518517,
  "fraud_score": 0.8542,
  "is_fraud": true,
  "risk_tier": {
    "tier": "HIGH RISK",
    "action": "ESCALATE — Enhanced analyst investigation required. Review transaction context and supporting evidence.",
    "color_code": "RED"
  },
  "risk_themes": [
    "Transaction Amount Anomaly",
    "Behavioral Timing"
  ],
  "top_shap": [
    {
      "category": "Transaction Amount Anomaly",
      "features": [
        {
          "feature": "amount_to_card_mean",
          "shap_value": 0.23145,
          "abs_impact": 0.23145
        }
      ],
      "narrative": "The amount is 4.2 times this card's average past amount.",
      "fatf_ref": "Context: scrutinising transactions against what is known about the customer is part of customer due diligence under FATF Recommendation 10.",
      "uk_ref": "Relevant to ongoing monitoring and analyst-review considerations under POCA 2002 and MLR 2017 Regulation 28, and FCA SYSC 6.3."
    }
  ],
  "narrative": {
    "investigation_brief": "This transaction of 1,250.50 is classified as HIGH RISK with a fraud score of 0.8542. The amount is 4.2 times this card's average past amount. Recommended action: ESCALATE — Enhanced analyst investigation required. Review transaction context and supporting evidence.",
    "compliance_notice": "AUTOMATED ESCALATION NOTICE — FOR ANALYST REVIEW:\n\nThis transaction has been flagged at HIGH RISK tier by the automated detection system...",
    "risk_tier": "HIGH RISK",
    "full_narrative": "This transaction of 1,250.50 is classified as HIGH RISK...\n\n------------------------------------------------------------\nAUTOMATED ESCALATION NOTICE — FOR ANALYST REVIEW:...",
    "narrative_source": "llm"
  },
  "model_version": "fraud_xgb_ieee",
  "pipeline_latency_ms": 1420.5
}
```

#### Response Fields Detailed Breakdown

| Field | Type | Description |
|---|---|---|
| `transaction_id` | `integer` | Echoes `TransactionID` from request |
| `fraud_score` | `float` | Model-estimated probability of fraud (range `0.0` to `1.0`, rounded to 4 decimals) |
| `is_fraud` | `boolean` | Binary classification (`true` if `fraud_score >= threshold` [currently 0.20], otherwise `false`) |
| `risk_tier` | `object` | Structured risk tier object (see [RiskTier Object](#risktier-object-post-predict)) |
| `risk_themes` | `array[string]` | Distinct list of categories for positive SHAP contributors in rank order (e.g. `["Transaction Amount Anomaly"]`) |
| `top_shap` | `array[object]` | Top risk-increasing features grouped by category (see [RiskGroup Object](#riskgroup-object-post-predict)). Empty `[]` if no positive features. |
| `narrative` | `object` \| `null` | Structured narrative object (see [NarrativeOutput Object](#narrativeoutput-object)). `null` if `generate_narrative` was `false`. |
| `model_version` | `string` | Identifies active model (always `"fraud_xgb_ieee"`) |
| `pipeline_latency_ms` | `float` | End-to-end execution time in milliseconds |

##### `RiskTier` Object (`POST /predict`)
| Field | Type | Allowed Values / Behavior |
|---|---|---|
| `tier` | `string` | `"HIGH RISK"` (score &ge; 0.75)<br>`"ELEVATED RISK"` (score &ge; 0.40)<br>`"MODERATE RISK"` (score &ge; the threshold, currently 0.20)<br>`"LOW RISK"` (score below the threshold) |
| `action` | `string` | Analyst procedural instruction (e.g. `"ESCALATE — Enhanced analyst investigation required..."`) |
| `color_code` | `string` \| `null` | Visual status badge color token: `"RED"`, `"AMBER"`, `"YELLOW"`, or `"GREEN"` |

##### `RiskGroup` Object (`POST /predict`)
| Field | Type | Description |
|---|---|---|
| `category` | `string` | Feature group name (e.g., `"Transaction Amount Anomaly"`, `"Behavioral Timing"`, `"Identity Association"`, `"Transaction History"`) |
| `features` | `array[object]` | Individual feature attributions belonging to this category: <br>&bull; `feature` (`string`): Feature column name<br>&bull; `shap_value` (`float`): Raw positive SHAP impact score<br>&bull; `abs_impact` (`float`): Absolute magnitude of SHAP contribution |
| `narrative` | `string` | Domain-specific, human-readable description of this risk signal |
| `fatf_ref` | `string` | Compliance mapping to FATF Recommendations (e.g., FATF Recommendation 10) |
| `uk_ref` | `string` | Regulatory mapping to UK AML framework (POCA 2002, MLR 2017 Reg 28, FCA SYSC 6.3) |

##### `NarrativeOutput` Object
| Field | Type | Allowed Values / Behavior |
|---|---|---|
| `investigation_brief` | `string` | Plain prose summary that restates the risk factors, written by Groq. Code then adds the recommended action and, when masked columns are mentioned, a note that their meaning is not known. A rule-based brief is used instead if Groq is unavailable, or if its text contains numbers or conclusions that are not in the facts |
| `compliance_notice` | `string` \| `null` | Statutory escalation notice under POCA 2002 s.330.<br>&bull; **`HIGH RISK`**: Full automated escalation block<br>&bull; **`ELEVATED RISK`**: Analyst review required block<br>&bull; **`MODERATE RISK` / `LOW RISK`**: `null` |
| `risk_tier` | `string` | Mirrors tier string (e.g. `"HIGH RISK"`) |
| `full_narrative` | `string` | `investigation_brief` concatenated with `compliance_notice` (separated by divider line), or just `investigation_brief` if notice is null |
| `narrative_source` | `string` \| `null` | `"llm"` if generated via Groq, `"fallback"` if Groq failed, the API key was missing, or its text failed the check against the facts |

---

### 3.3 `PATCH /predictions/{transaction_id}`

**Purpose:** Updates the triage status for a transaction by **appending a new immutable entry** to the `status_history` audit table, while concurrently updating the denormalized status cache on the `prediction_log` row. Supports reopening cases to `"pending"` and optional rationale notes.

#### Request Path Parameters
| Parameter | Type | Required | Description |
|---|---|---|---|
| `transaction_id` | `string` | Yes | Transaction ID to update (e.g. `"3518517"`) |

#### Request Headers
- `Content-Type: application/json`

#### Request Body (`AnalystAction`)
| Field | Type | Required | Allowed Enum Values / Behavior | Description |
|---|---|---|---|---|
| `status` | `string` | Yes | `"pending"`<br>`"confirmed_fraud"`<br>`"false_positive"`<br>`"escalated"` | New triage status. `"pending"` is explicitly supported to allow reopening previously decided transactions. |
| `analyst_id` | `string` | Yes | *(Any non-empty string)* | Identifier of the reviewing analyst (e.g. `"analyst_42"`) |
| `note` | `string` \| `null` | No (default `null`) | *(Any string or null)* | Optional free-text explanation/rationale for the triage decision |

```json
{
  "status": "confirmed_fraud",
  "analyst_id": "analyst_42",
  "note": "Cardholder confirmed transaction was unauthorized from overseas IP"
}
```

#### Response (`200 OK`)
```json
{
  "transaction_id": "3518517",
  "status": "confirmed_fraud",
  "analyst_id": "analyst_42",
  "action_timestamp": "2026-10-02T06:50:00.123456+00:00",
  "note": "Cardholder confirmed transaction was unauthorized from overseas IP"
}
```

#### Response Fields
| Field | Type | Description |
|---|---|---|
| `transaction_id` | `string` | Transaction identifier |
| `status` | `string` | The newly applied status |
| `analyst_id` | `string` | Analyst ID associated with this action |
| `action_timestamp` | `string` (ISO 8601) | Server UTC timestamp when this action was recorded |
| `note` | `string` \| `null` | Echoes the analyst rationale note provided (or `null`) |

#### Notable Behavior & Errors
- **Append-Only Audit Guarantee:** This call inserts a new row into `status_history` and updates `prediction_log` denormalized fields. Past decisions are preserved.
- **`404 Not Found`**: If `transaction_id` does not match any record in `prediction_log`, returns `{"detail": "Transaction not found"}`.
- **`422 Unprocessable Entity`**: If `status` is not one of `"pending"`, `"confirmed_fraud"`, `"false_positive"`, `"escalated"`, or if `analyst_id` is missing.

---

### 3.4 `GET /predictions/{transaction_id}/history`

**Purpose:** Returns the complete, ordered chronological audit trail (`status_history` records) for a given transaction. Used by the frontend to render the decision timeline, historical status transitions, analyst revisions, and notes.

#### Request Path Parameters
| Parameter | Type | Required | Description |
|---|---|---|---|
| `transaction_id` | `string` | Yes | Transaction ID (e.g. `"3518517"`) |

#### Request Headers
- None required

#### Sorting Order
> [!NOTE]
> History records are returned in **chronological order (oldest first)** (`timestamp ASC, id ASC`) so frontend components can easily map and display the timeline from initial review to subsequent corrections.

#### Response (`200 OK`)
```json
[
  {
    "id": 1,
    "transaction_id": "3518517",
    "status": "confirmed_fraud",
    "analyst_id": "analyst_42",
    "timestamp": "2026-10-02T06:50:00.123456+00:00",
    "note": "Unusual velocity and foreign IP match"
  },
  {
    "id": 2,
    "transaction_id": "3518517",
    "status": "false_positive",
    "analyst_id": "senior_analyst_9",
    "timestamp": "2026-10-02T07:15:00.123456+00:00",
    "note": "Customer verified cardholder travel notification on file; corrected"
  }
]
```

#### Response Item Fields
| Field | Type | Description |
|---|---|---|
| `id` | `integer` | Primary key ID of the `status_history` record |
| `transaction_id` | `string` | Transaction identifier |
| `status` | `string` | Status assigned at this transition point (`"pending"`, `"confirmed_fraud"`, `"false_positive"`, `"escalated"`) |
| `analyst_id` | `string` | ID of the analyst who performed this transition |
| `timestamp` | `string` (ISO 8601) | When this status change was logged (UTC) |
| `note` | `string` \| `null` | Analyst rationale entered at this transition, or `null` |

#### Notable Behavior & Errors
- If the transaction exists in `prediction_log` but has never been triaged via `PATCH`, returns an empty list `[]`.
- **`404 Not Found`**: If `transaction_id` does not exist in `prediction_log`, returns `{"detail": "Transaction not found"}`.

---

### 3.5 `GET /predictions`

**Purpose:** Fetches a paginated list of logged predictions and current audit statuses from PostgreSQL, sorted by creation timestamp descending (newest first). Supports substring filtering by transaction ID and exact filtering by status.

#### Query Parameters
| Parameter | Type | Required | Default | Description |
|---|---|---|---|---|
| `limit` | `integer` | No | `20` | Maximum number of records to return, 1 to 100 (otherwise 422) |
| `offset` | `integer` | No | `0` | Number of records to skip (for pagination) |
| `status` | `string` | No | `null` | Exact match filter on review status (`"pending"`, `"confirmed_fraud"`, `"false_positive"`, `"escalated"`) |
| `transaction_id` | `string` | No | `null` | Substring match filter on `transaction_id` (SQL `LIKE %transaction_id%`) |

#### Response (`200 OK`)
```json
{
  "total": 42,
  "results": [
    {
      "id": 105,
      "transaction_id": "3518517",
      "timestamp": "2026-10-02T06:40:12.345678+00:00",
      "is_fraud": true,
      "fraud_score": 0.8542,
      "risk_tier": "HIGH RISK",
      "model_version": "fraud_xgb_ieee",
      "status": "confirmed_fraud",
      "analyst_id": "analyst_42",
      "action_timestamp": "2026-10-02T06:50:00.123456+00:00",
      "top_shap": [
        {
          "feature": "amount_to_card_mean",
          "category": "Transaction Amount Anomaly",
          "shap_value": 0.23145,
          "direction": "increases fraud risk",
          "narrative": "The amount is 4.2 times this card's average past amount.",
          "fatf_ref": "Context: scrutinising transactions against what is known about the customer is part of customer due diligence under FATF Recommendation 10.",
          "uk_ref": "Relevant to ongoing monitoring and analyst-review considerations...",
          "abs_impact": 0.23145
        }
      ],
      "narrative": {
        "investigation_brief": "This transaction of 1,250.50 is classified as HIGH RISK...",
        "compliance_notice": "AUTOMATED ESCALATION NOTICE — FOR ANALYST REVIEW:\n\n...",
        "risk_tier": "HIGH RISK",
        "full_narrative": "This transaction of 1,250.50 is classified as HIGH RISK...\n\n...",
        "llm_model": "openai/gpt-oss-120b",
        "narrative_source": "llm"
      }
    }
  ]
}
```

#### Response Fields Detailed Breakdown

| Field | Type | Description |
|---|---|---|
| `total` | `integer` | Total count of rows matching the query filters across the entire table (used for frontend pagination) |
| `results` | `array[object]` | Array of serialized prediction audit records (empty `[]` if no matches) |

##### Record Object Fields inside `results`
| Field | Type | Description |
|---|---|---|
| `id` | `integer` | Internal database auto-incrementing primary key |
| `transaction_id` | `string` | Transaction identifier stored in DB |
| `timestamp` | `string` (ISO 8601) | When the prediction was originally executed and logged |
| `is_fraud` | `boolean` | Binary model prediction flag |
| `fraud_score` | `float` | Model prediction probability (0.0 to 1.0) |
| `risk_tier` | `string` | **Plain string** (e.g. `"HIGH RISK"`, `"ELEVATED RISK"`, `"MODERATE RISK"`, `"LOW RISK"`). *Notice: not an object.* |
| `model_version` | `string` | Model version (e.g. `"fraud_xgb_ieee"`) |
| `status` | `string` | Current review status: `"pending"`, `"confirmed_fraud"`, `"false_positive"`, or `"escalated"` |
| `analyst_id` | `string` \| `null` | Analyst identifier for latest action, or `null` if pending |
| `action_timestamp` | `string` \| `null` | Timestamp of latest action, or `null` if pending |
| `top_shap` | `array[object]` | **Flat list** of top 5 SHAP feature contributions. Empty `[]` if null. |
| `narrative` | `object` \| `null` | Full narrative object deserialized from JSON in database, or `null` |

---

## 4. Database Schema Reference

### 4.1 Table: `prediction_log`
Primary inference audit table. Each row represents one transaction scoring event.

| Column | Type | Nullable | Description |
|---|---|---|---|
| `id` | `INTEGER` (PK, Serial) | No | Auto-incrementing primary key |
| `transaction_id` | `VARCHAR(50)` (Indexed) | No | Transaction identifier |
| `timestamp` | `TIMESTAMP` (Indexed) | No | Inference timestamp (UTC) |
| `fraud_score` | `FLOAT` | No | Fraud probability (0.0 - 1.0) |
| `is_fraud` | `BOOLEAN` | No | Binary decision flag |
| `risk_tier` | `VARCHAR(20)` | Yes | Risk tier name string |
| `model_version` | `VARCHAR(50)` | Yes | Model version tag |
| `shap_json` | `TEXT` | Yes | JSON string of flat top SHAP features |
| `narrative` | `TEXT` | Yes | JSON string of generated narrative dict |
| `pipeline_latency_ms` | `FLOAT` | Yes | Wall-clock pipeline execution time |
| `status` | `VARCHAR(20)` | No | Current cached status (`default: 'pending'`) |
| `analyst_id` | `VARCHAR(50)` | Yes | Current cached analyst ID |
| `action_timestamp` | `TIMESTAMP` | Yes | Timestamp of latest analyst action |

### 4.2 Table: `status_history`
Append-only audit trail table. Every call to `PATCH /predictions/{transaction_id}` creates a new row.

| Column | Type | Nullable | Description |
|---|---|---|---|
| `id` | `INTEGER` (PK, Serial) | No | Auto-incrementing primary key |
| `transaction_id` | `VARCHAR(50)` (Indexed) | No | Foreign-key-like reference to transaction |
| `status` | `VARCHAR(20)` | No | Status set (`pending`, `confirmed_fraud`, `false_positive`, `escalated`) |
| `analyst_id` | `VARCHAR(50)` | No | ID of analyst who made the update |
| `timestamp` | `TIMESTAMP` (Indexed) | No | Timestamp of the update (UTC) |
| `note` | `TEXT` | Yes | Optional analyst rationale / notes |

#### Migration Script
To apply this table to an existing PostgreSQL database without touching `prediction_log`:
```bash
python ml-service/run_migration_status_history.py
```

---

## 5. Frontend Contract Comparison & Cheat Sheet

| Attribute | In `POST /predict` Response | In `GET /predictions` Response Item | In `GET /predictions/{id}/history` Item |
|---|---|---|---|
| **`risk_tier`** | **Object**: `{ tier, action, color_code }` | **String**: `"HIGH RISK"`, etc. | N/A |
| **`top_shap`** | **Grouped Array**: `RiskGroup[]` (positive only) | **Flat Array**: `FlatShapItem[]` (both positive & negative) | N/A |
| **`status`** | N/A (new prediction) | **Current cached status** string | **Status at this transition** string |
| **`analyst_id`** | N/A | **Latest analyst** or `null` | **Analyst who took this action** |
| **`note`** | N/A | N/A | **Analyst rationale note** or `null` |
| **`timestamp`** | N/A | **Inference time** (`timestamp`) | **Transition time** (`timestamp`) |

---

## 6. TypeScript Interfaces for Frontend Codebases

```typescript
// ==========================================
// Status & Tier Types
// ==========================================
export type RiskTierString = 'HIGH RISK' | 'ELEVATED RISK' | 'MODERATE RISK' | 'LOW RISK';
export type RiskColorCode = 'RED' | 'AMBER' | 'YELLOW' | 'GREEN';
export type AnalystStatus = 'pending' | 'confirmed_fraud' | 'false_positive' | 'escalated';

// ==========================================
// POST /predict Types
// ==========================================
export interface FeatureContribution {
  feature: string;
  shap_value: number;
  abs_impact: number;
}

export interface RiskGroup {
  category: string;
  features: FeatureContribution[];
  narrative: string;
  fatf_ref: string;
  uk_ref: string;
}

export interface RiskTierObject {
  tier: RiskTierString;
  action: string;
  color_code: RiskColorCode;
}

export interface NarrativeOutput {
  investigation_brief: string;
  compliance_notice: string | null;
  risk_tier: RiskTierString;
  full_narrative: string;
  narrative_source?: 'llm' | 'fallback' | null;
}

export interface PredictionResponse {
  transaction_id: number;
  fraud_score: number;
  is_fraud: boolean;
  risk_tier: RiskTierObject;
  risk_themes: string[];
  top_shap: RiskGroup[];
  narrative: NarrativeOutput | null;
  model_version: string;
  pipeline_latency_ms: number;
}

// ==========================================
// PATCH /predictions/:transaction_id Types
// ==========================================
export interface AnalystActionRequest {
  status: AnalystStatus;
  analyst_id: string;
  note?: string | null;
}

export interface AnalystActionResponse {
  transaction_id: string;
  status: AnalystStatus;
  analyst_id: string;
  action_timestamp: string;
  note?: string | null;
}

// ==========================================
// GET /predictions/:transaction_id/history Types
// ==========================================
export interface StatusHistoryRecord {
  id: number;
  transaction_id: string;
  status: AnalystStatus;
  analyst_id: string;
  timestamp: string;
  note: string | null;
}

export type PredictionHistoryResponse = StatusHistoryRecord[];

// ==========================================
// GET /predictions Types (Audit Log List)
// ==========================================
export interface FlatShapItem {
  feature: string;
  category: string;
  shap_value: number;
  direction: 'increases fraud risk' | 'reduces fraud risk';
  narrative: string;
  fatf_ref: string;
  uk_ref: string;
  abs_impact: number;
}

export interface AuditNarrativeOutput extends NarrativeOutput {
  llm_model?: string;
}

export interface PredictionLogRecord {
  id: number;
  transaction_id: string;
  timestamp: string;
  is_fraud: boolean;
  fraud_score: number;
  risk_tier: RiskTierString; // String in audit log!
  model_version: string;
  status: AnalystStatus;
  analyst_id: string | null;
  action_timestamp: string | null;
  top_shap: FlatShapItem[]; // Flat list in audit log!
  narrative: AuditNarrativeOutput | null;
}

export interface PredictionsListResponse {
  total: number;
  results: PredictionLogRecord[];
}
```
