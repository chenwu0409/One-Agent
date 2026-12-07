"""Common immutable record base, without runtime or filesystem dependencies."""
from pydantic import BaseModel, ConfigDict


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
