from pathlib import Path
from dotenv import dotenv_values
from pydantic import BaseModel, Field
from typing import Literal

ROOT = Path(__file__).resolve().parent.parent

class Settings(BaseModel):
    engine_version: Literal['legacy','legacy_fixed','v2','v3'] = 'v3'
    allow_llm_summary: bool = False
    window: int = Field(12000, ge=2000)
    output: int = Field(800, ge=64)
    trigger: float = Field(0.8, gt=0, le=1)
    max_calls: int = Field(30, ge=1)
    max_tokens: int = Field(100000, ge=1)
    max_credits: float | None = Field(None, gt=0)
    max_steps: int = Field(15, ge=1)
    request_timeout: float = Field(180, gt=0)
    offload_tokens: int = 600
    top_k: int = 3
    disabled: set[str] = Field(default_factory=set)
    input_price: float | None = None
    output_price: float | None = None
    embedding_price: float | None = None

def credentials():
    # Intentionally never search parent directories or inherit API configuration.
    return dict(dotenv_values(ROOT / '.env', encoding='utf-8-sig'))
