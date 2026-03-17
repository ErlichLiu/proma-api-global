from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_admin_user
from app.models.model import Model
from app.models.usage import UsageLog
from app.models.user import User
from app.schemas.usage import DateFilter, UsageLogItem, UsageLogResponse, UsageStats

router = APIRouter()


@router.get("", response_model=UsageLogResponse)
async def list_usage_logs(
    user_id: Optional[str] = None,
    date_filter: DateFilter = DateFilter.TODAY,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """List usage logs (admin only)"""
    query = db.query(UsageLog)

    # Filter by user
    if user_id:
        query = query.filter(UsageLog.userId == user_id)

    # Filter by date
    now = datetime.utcnow()
    if date_filter == DateFilter.TODAY:
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(UsageLog.createdAt >= start_of_day)
    elif date_filter == DateFilter.YESTERDAY:
        start_of_yesterday = (now - timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end_of_yesterday = now.replace(hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(UsageLog.createdAt >= start_of_yesterday)
        query = query.filter(UsageLog.createdAt < end_of_yesterday)

    # Get total count
    total = query.count()

    # Calculate stats
    stats_query = query.with_entities(
        func.count(UsageLog.id).label("totalRequests"),
        func.coalesce(func.sum(UsageLog.inputTokens), 0).label("totalInputTokens"),
        func.coalesce(func.sum(UsageLog.outputTokens), 0).label("totalOutputTokens"),
        func.coalesce(func.sum(UsageLog.totalCost), Decimal("0")).label("totalCost"),
    ).first()

    stats = UsageStats(
        totalRequests=stats_query.totalRequests or 0,
        totalInputTokens=stats_query.totalInputTokens or 0,
        totalOutputTokens=stats_query.totalOutputTokens or 0,
        totalCost=stats_query.totalCost or Decimal("0"),
    )

    # Paginate
    skip = (page - 1) * page_size
    logs = query.order_by(UsageLog.createdAt.desc()).offset(skip).limit(page_size).all()

    # Build response items with model names
    items = []
    for log in logs:
        model = db.query(Model).filter(Model.id == log.modelId).first()
        items.append(
            UsageLogItem(
                id=log.id,
                modelId=log.modelId,
                modelName=model.name if model else log.modelId,
                conversationId=log.conversationId,
                inputTokens=log.inputTokens,
                outputTokens=log.outputTokens,
                totalCost=log.totalCost,
                createdAt=log.createdAt,
            )
        )

    return UsageLogResponse(items=items, total=total, page=page, pageSize=page_size, stats=stats)
