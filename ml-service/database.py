from sqlalchemy import create_engine,Column,String,Float,Boolean,Integer,DateTime,Text
from sqlalchemy.orm import DeclarativeBase,Mapped,mapped_column,sessionmaker
import os
import json
from typing import Optional
from dotenv import load_dotenv
from datetime import datetime,UTC
load_dotenv()
DATABASE_URL=os.environ.get('DATABASE_URL')
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set. Add it to .env or to the service's environment variables.")
# Neon closes idle connections. pool_pre_ping tests a connection before reusing it and
# reconnects if it is dead, so the first request after a quiet spell does not fail.
engine=create_engine(DATABASE_URL,pool_pre_ping=True)
SessionLocal=sessionmaker(bind=engine)

class Base(DeclarativeBase):
    pass

class PredictionLog(Base):
    """
    Audit log table — every API call logged with full context.
    shap_json stores the FLAT, ungrouped SHAP output (top_shap_flat from
    pipeline.py) — grouping by risk category is presentation logic and
    happens only in the API response, never in this table.
    """

    __tablename__="prediction_log"
    id:Mapped[int]=mapped_column(Integer,primary_key=True,autoincrement=True)
    transaction_id:Mapped[str]=mapped_column(String(50),nullable=False,index=True)
    timestamp:Mapped[datetime]=mapped_column(DateTime,default=lambda:datetime.now(UTC),index=True)
    fraud_score: Mapped[float]=mapped_column(Float, nullable=False)
    is_fraud: Mapped[bool]=mapped_column(Boolean, nullable=False)
    risk_tier: Mapped[str]=mapped_column(String(20))
    model_version: Mapped[str]=mapped_column(String(50))

    shap_json: Mapped[str]=mapped_column(Text)   # json.dumps(top_shap_flat)
    narrative: Mapped[str]=mapped_column(Text)   # json.dumps(narrative dict)
    pipeline_latency_ms: Mapped[float]=mapped_column(Float)

    # What the decision was based on. Nullable: rows logged before these existed have neither.
    input_json: Mapped[Optional[str]]=mapped_column(Text, nullable=True)   # json.dumps(raw transaction)
    threshold: Mapped[Optional[float]]=mapped_column(Float, nullable=True)

    status: Mapped[str]=mapped_column(String(20), default="pending", server_default="pending", nullable=False)
    analyst_id: Mapped[str]=mapped_column(String(50), nullable=True)
    action_timestamp: Mapped[datetime]=mapped_column(DateTime, nullable=True)


class StatusHistory(Base):
    """
    Append-only audit trail for analyst status updates and notes.
    Every update (including reopening to pending) is recorded as a new row.
    The status_history table is the authoritative source of truth.
    """
    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    analyst_id: Mapped[str] = mapped_column(String(50), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC), nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


def init_db():
    # Create tables if they dont exist
    Base.metadata.create_all(bind=engine)
    print("Database tables created")

def log_prediction(result:dict,transaction:dict):
    """
    Write a prediction result to the audit log.
    Expects result['top_shap_flat'] — the flat list from pipeline.py,
    not the grouped 'top_shap' used in the API response.
    transaction is the validated request, stored so the decision can be re-run.
    """
    db=SessionLocal()
    try:
        log=PredictionLog(
            transaction_id=result['transaction_id'],
            fraud_score=result['fraud_score'],
            is_fraud=result['is_fraud'],
            risk_tier=result['risk_tier']['tier'],
            model_version=result['model_version'],
            shap_json=json.dumps(result['top_shap_flat']),
            narrative=json.dumps(result.get('narrative')),
            pipeline_latency_ms=result.get('pipeline_latency_ms'),
            input_json=json.dumps(transaction),
            threshold=result['threshold'],
        )    
        db.add(log)
        db.commit()
    except Exception as e:
        db.rollback()
        raise e
    finally:
        db.close()

def add_analyst_columns():
    """Run once against Neon to patch the existing table. Safe to re-run — IF NOT EXISTS guards it."""
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("""
            ALTER TABLE prediction_log
            ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'pending',
            ADD COLUMN IF NOT EXISTS analyst_id VARCHAR(50),
            ADD COLUMN IF NOT EXISTS action_timestamp TIMESTAMP;
        """))
        conn.commit()
    print("Analyst columns added")

def add_audit_columns():
    """Run once on an existing database, before deploying code that writes these columns. Safe to re-run."""
    from sqlalchemy import text
    with engine.connect() as conn:
        # Fail fast instead of queueing behind a busy table and blocking the app.
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        conn.execute(text("""
            ALTER TABLE prediction_log
            ADD COLUMN IF NOT EXISTS input_json TEXT,
            ADD COLUMN IF NOT EXISTS threshold DOUBLE PRECISION;
        """))
        conn.commit()
    print("Audit columns added")

def create_status_history_table():
    """Create status_history table and indexes if they do not exist without touching prediction_log."""
    from sqlalchemy import text
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS status_history (
                id SERIAL PRIMARY KEY,
                transaction_id VARCHAR(50) NOT NULL,
                status VARCHAR(20) NOT NULL,
                analyst_id VARCHAR(50) NOT NULL,
                timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                note TEXT
            );
            CREATE INDEX IF NOT EXISTS ix_status_history_transaction_id ON status_history (transaction_id);
            CREATE INDEX IF NOT EXISTS ix_status_history_timestamp ON status_history (timestamp);
        """))
        conn.commit()
    print("status_history table and indexes created")

