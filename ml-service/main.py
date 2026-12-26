from fastapi import FastAPI,HTTPException,Query,Request,Security
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel,Field,field_validator
from pydantic_core import PydanticCustomError
from typing import Optional,List,Dict,Literal
import time
import json
import logging
import os
import secrets
from datetime import datetime,UTC
from pipeline import predict_and_explain,MODEL_VERSION,MLFLOW_RUN_ID,preprocess_transaction
from database import log_prediction,init_db,SessionLocal,PredictionLog,StatusHistory
from contextlib import asynccontextmanager
logger=logging.getLogger(__name__)

# .env is already loaded by the database import above
API_KEY=os.environ.get("API_KEY")
if not API_KEY:
    raise RuntimeError("API_KEY is not set. Add it to .env or to the service's environment variables.")
# Comma-separated browser origins, e.g. "http://localhost:3000". Empty means no browser access.
ALLOWED_ORIGINS=[o.strip() for o in os.environ.get("ALLOWED_ORIGINS","").split(",") if o.strip()]

api_key_header=APIKeyHeader(name="X-API-Key",auto_error=False)

def require_api_key(request:Request,key:Optional[str]=Security(api_key_header)):
    """Applied to the whole app, so new endpoints are protected by default. Only /health is open."""
    if request.url.path=="/health":
        return
    if not key or not secrets.compare_digest(key.encode(),API_KEY.encode()):
        raise HTTPException(status_code=401,detail="Missing or invalid API key")

@asynccontextmanager
async def lifespan(app:FastAPI):
    # Startup
    init_db()
    print("Database initialized")
    # pandas builds each lookup's search index on first use, and simultaneous first
    # requests crash on a half-built one. This dummy transaction builds them all before
    # any request is accepted. It is not scored or saved.
    preprocess_transaction(TransactionRequest(
        TransactionID=0,TransactionDT=0,TransactionAmt=1.0,ProductCD="W",card1=0).model_dump())
    yield

app=FastAPI(title='Fraud Intelligence Platform',
            description='Explainable fraud detection with SHAP narratives and compliance-mapped audit logging',
            version="1.0.0",lifespan=lifespan,
            dependencies=[Security(require_api_key)],)
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type","X-API-Key"],
)

@app.exception_handler(RequestValidationError)
def validation_error(request:Request,exc:RequestValidationError):
    # The 422 body repeats the bad input. Infinity is not valid JSON, so send it as text.
    errors=json.loads(json.dumps(jsonable_encoder(exc.errors())),parse_constant=str)
    return JSONResponse(status_code=422,content={"detail":errors})

# Far above any real value (the largest in the dataset is about 16 million), but small
# enough that the engineered features still fit in the model's float32 input.
MAX_NUMBER=1e15

class TransactionRequest(BaseModel):
    # Required core
    TransactionID:int
    TransactionDT:int
    TransactionAmt:float=Field(...,gt=0)
    ProductCD:str
    card1:int

    # Card metadata (optional)
    card2:Optional[float]=None
    card3:Optional[float]=None
    card4:Optional[str]=None
    card5:Optional[float]=None
    card6:Optional[str]=None

    # Address
    addr1:Optional[float]=None
    addr2:Optional[float]=None
    dist1:Optional[float]=None
    dist2:Optional[float]=None

    # Email
    P_emaildomain:Optional[str]=None
    R_emaildomain:Optional[str]=None

    # Device
    DeviceType:Optional[str]=None

    # C1-C14
    C1:Optional[float]=None
    C2:Optional[float]=None
    C3:Optional[float]=None
    C4:Optional[float]=None
    C5:Optional[float]=None
    C6:Optional[float]=None
    C7:Optional[float]=None
    C8:Optional[float]=None
    C9:Optional[float]=None
    C10:Optional[float]=None
    C11:Optional[float]=None
    C12:Optional[float]=None
    C13:Optional[float]=None
    C14:Optional[float]=None

    # D1-D15
    D1:Optional[float]=None
    D2:Optional[float]=None
    D3:Optional[float]=None
    D4:Optional[float]=None
    D5:Optional[float]=None
    D6:Optional[float]=None
    D7:Optional[float]=None
    D8:Optional[float]=None
    D9:Optional[float]=None
    D10:Optional[float]=None
    D11:Optional[float]=None
    D12:Optional[float]=None
    D13:Optional[float]=None
    D14:Optional[float]=None
    D15:Optional[float]=None

    # --- M1-M9 (match flags, T/F strings — mapped downstream)
    M1: Optional[str] = None
    M2: Optional[str] = None
    M3: Optional[str] = None
    M4: Optional[str] = None
    M5: Optional[str] = None
    M6: Optional[str] = None
    M7: Optional[str] = None
    M8: Optional[str] = None
    M9: Optional[str] = None

    # --- id_ numeric (passed through raw) ---
    id_01: Optional[float] = None
    id_02: Optional[float] = None
    id_03: Optional[float] = None
    id_04: Optional[float] = None
    id_05: Optional[float] = None
    id_06: Optional[float] = None
    id_07: Optional[float] = None
    id_08: Optional[float] = None
    id_09: Optional[float] = None
    id_10: Optional[float] = None
    id_11: Optional[float] = None
    id_13: Optional[float] = None
    id_14: Optional[float] = None
    id_17: Optional[float] = None
    id_18: Optional[float] = None
    id_19: Optional[float] = None
    id_20: Optional[float] = None
    id_21: Optional[float] = None
    id_22: Optional[float] = None
    id_24: Optional[float] = None
    id_25: Optional[float] = None
    id_26: Optional[float] = None
    id_32: Optional[float] = None

    # --- id_ categorical (freq-encoded in feature_engineering.py) ---
    id_12: Optional[str] = None
    id_15: Optional[str] = None
    id_16: Optional[str] = None
    id_23: Optional[str] = None
    id_27: Optional[str] = None
    id_28: Optional[str] = None
    id_29: Optional[str] = None
    id_30: Optional[str] = None
    id_31: Optional[str] = None
    id_33: Optional[str] = None
    id_34: Optional[str] = None
    id_35: Optional[str] = None
    id_36: Optional[str] = None
    id_37: Optional[str] = None
    id_38: Optional[str] = None

    generate_narrative: bool = True

    @field_validator("*")
    @classmethod
    def number_in_range(cls,v):
        if isinstance(v,(int,float)) and abs(v)>MAX_NUMBER:
            raise PydanticCustomError("number_out_of_range","Number is infinite or too large")
        return v

class FeatureContribution(BaseModel):
    feature: str
    shap_value: float
    abs_impact: float

class RiskGroup(BaseModel):
    category: str
    features: List[FeatureContribution]
    narrative: str
    fatf_ref: str
    uk_ref: str

class RiskTier(BaseModel):
    tier:str
    action:str
    color_code:Optional[str]=None

class NarrativeOutput(BaseModel):
    investigation_brief:str
    compliance_notice:Optional[str]
    risk_tier:str
    full_narrative:str
    narrative_source:Optional[str]=None

class PredictionResponse(BaseModel):
    transaction_id:int
    fraud_score:float
    is_fraud:bool
    risk_tier:RiskTier
    risk_themes:List[str]=[]
    top_shap:List[RiskGroup]
    narrative:Optional[NarrativeOutput]
    model_version:str
    pipeline_latency_ms:float

class AnalystAction(BaseModel):
    status: Literal["pending", "confirmed_fraud", "false_positive", "escalated"]
    analyst_id: str
    note: Optional[str] = None

startup_time=datetime.now(UTC)

@app.get("/health")
def health():
    return{
        "status":"healthy",
        "model_version":MODEL_VERSION,
        "mlflow_run_id":MLFLOW_RUN_ID,
        "uptime_seconds":int((datetime.now(UTC)-startup_time).total_seconds()),
        "timestamp":datetime.now(UTC).isoformat()
    }



@app.post("/predict",response_model=PredictionResponse)
def predict(request:TransactionRequest):
    txn=request.model_dump()
    generate_narrative=txn.pop("generate_narrative")

    try:
        result=predict_and_explain(txn,generate_narrative=generate_narrative)
    
    except Exception:
        # Details go to the server log only; the caller gets a generic message.
        logger.exception("Prediction failed for transaction %s",request.TransactionID)
        raise HTTPException(status_code=500,detail="Prediction failed. Please try again.")
    
    try:
        log_prediction(result,txn)
    except Exception:
        # No record, no decision: an unlogged score would break the audit trail.
        logger.exception("Audit log write failed")
        raise HTTPException(status_code=503,detail="Prediction could not be recorded. Please try again.")
    
    return result


@app.patch("/predictions/{transaction_id}")
def update_prediction_status(transaction_id: str, action: AnalystAction):
    db = SessionLocal()
    try:
        # A transaction scored more than once has several rows; the decision applies to all of them
        records = db.query(PredictionLog).filter(
            PredictionLog.transaction_id == transaction_id
        ).all()

        if not records:
            raise HTTPException(status_code=404, detail="Transaction not found")

        now = datetime.now(UTC)

        # 1. Append new entry into append-only status_history table (source of truth)
        history_entry = StatusHistory(
            transaction_id=transaction_id,
            status=action.status,
            analyst_id=action.analyst_id,
            timestamp=now,
            note=action.note,
        )
        db.add(history_entry)

        # 2. Update denormalized cache on every PredictionLog row for fast queries
        for record in records:
            record.status = action.status
            record.analyst_id = action.analyst_id
            record.action_timestamp = now

        db.commit()

        return {
            "transaction_id": transaction_id,
            "status": action.status,
            "analyst_id": action.analyst_id,
            "action_timestamp": now.isoformat(),
            "note": action.note,
        }
    finally:
        db.close()


@app.get("/predictions/{transaction_id}/history")
def get_prediction_history(transaction_id: str):
    db = SessionLocal()
    try:
        record = db.query(PredictionLog).filter(
            PredictionLog.transaction_id == transaction_id
        ).first()

        if not record:
            raise HTTPException(status_code=404, detail="Transaction not found")

        # Ordered chronologically (oldest first) for timeline rendering
        rows = (
            db.query(StatusHistory)
            .filter(StatusHistory.transaction_id == transaction_id)
            .order_by(StatusHistory.timestamp.asc(), StatusHistory.id.asc())
            .all()
        )

        return [
            {
                "id": r.id,
                "transaction_id": r.transaction_id,
                "status": r.status,
                "analyst_id": r.analyst_id,
                "timestamp": r.timestamp.isoformat(),
                "note": r.note,
            }
            for r in rows
        ]
    finally:
        db.close()


@app.get("/predictions")
def get_predictions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status: Optional[str] = None,
    transaction_id: Optional[str] = None,
):
    db = SessionLocal()
    try:
        query = db.query(PredictionLog)

        if transaction_id:
            query = query.filter(PredictionLog.transaction_id.contains(transaction_id))
        if status:
            query = query.filter(PredictionLog.status == status)

        total = query.count()
        rows = query.order_by(PredictionLog.timestamp.desc()).offset(offset).limit(limit).all()

        return {
            "total": total,
            "results": [
                {
                    "id": r.id,
                    "transaction_id": r.transaction_id,
                    "timestamp": r.timestamp.isoformat(),
                    "is_fraud": r.is_fraud,
                    "fraud_score": r.fraud_score,
                    "risk_tier": r.risk_tier,
                    "model_version": r.model_version,
                    "status": r.status,
                    "analyst_id": r.analyst_id,
                    "action_timestamp": r.action_timestamp.isoformat() if r.action_timestamp else None,
                    "top_shap": json.loads(r.shap_json) if r.shap_json else [],
                    "narrative": json.loads(r.narrative) if r.narrative else None,
                }
                for r in rows
            ],
        }
    finally:
        db.close()

# Old code under
# @app.get("/predictions")
# def get_predictions(limit:int=20):
#     db=SessionLocal()
#     rows=(db.query(PredictionLog).order_by(PredictionLog.timestamp.desc()).limit(limit).all())
#     db.close()

#     return [
#         {
#             "id":r.id,
#             "transaction_id":r.transaction_id,
#             "timestamp":r.timestamp.isoformat(),
#             "is_fraud":r.is_fraud,
#             "fraud_score":r.fraud_score,
#             "risk_tier":r.risk_tier,
#             "model_version":r.model_version,
#             "top_shap":json.loads(r.shap_json)if r.shap_json else [],
#             "narrative":json.loads(r.narrative) if r.narrative else None,
#         }
#         for r in rows
#     ]
