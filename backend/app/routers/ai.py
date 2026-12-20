from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.ai import extractor
from app.ai.extractor import MAX_TEXT, AIUnavailable, DonationDraft
from app.errors import ServiceUnavailable
from app.routers.deps import require_organizer
from app.services.operations import Actor

router = APIRouter(tags=["donations"])


class ParseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=3, max_length=MAX_TEXT)


def get_extractor() -> extractor.Extractor | None:
    return None  # None = the production chain: Bedrock, then the fallback provider


@router.post("/donations/parse", response_model=DonationDraft)
def parse(body: ParseBody, _: Actor = Depends(require_organizer), extract=Depends(get_extractor)) -> DonationDraft:
    """Draft donation rows from free text (Amazon Bedrock, then the fallback provider). Writes nothing:
    the organizer reviews the draft and confirms it through /donations/confirm."""
    try:
        return extractor.parse_donation_text(body.text, extract)
    except AIUnavailable as exc:
        raise ServiceUnavailable(f"{exc} Enter the rows manually below.", code="AI_UNAVAILABLE") from exc
