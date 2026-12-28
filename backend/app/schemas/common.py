from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    code: str = Field(..., description="Machine-readable error code.")
    message: str = Field(..., description="Human-readable error description.")
    details: list[str] = Field(default_factory=list, description="Optional validation or context details.")
