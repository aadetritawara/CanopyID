from datetime import datetime
from typing import List, Optional

from db.models import Status
from pydantic import BaseModel, ConfigDict


class BirdResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    bird_name: str
    confidence_score: float
    start_time: float
    end_time: float


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: Status
    created_at: datetime

    latitude: Optional[float] = None
    longitude: Optional[float] = None

    result_profile: Optional[str] = None  # optional until langchain is done
    classifications: List[BirdResponse] = (
        []
    )  # empty until worker done with bird classification


class JobCreateResponse(BaseModel):
    job_id: int
