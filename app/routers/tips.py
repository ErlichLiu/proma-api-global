from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tip import Tip
from app.schemas.tip import TipResponse, TipsListResponse

router = APIRouter()


@router.get("", response_model=TipsListResponse)
async def list_tips(db: Session = Depends(get_db)):
    """List all enabled tips ordered by sortOrder descending (public endpoint, no auth required)"""
    tips = db.query(Tip).filter(Tip.isEnabled == True).order_by(Tip.sortOrder.desc()).all()

    return TipsListResponse(tips=[TipResponse.model_validate(tip) for tip in tips])
