from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.changelog import Changelog, ChangelogComment
from app.models.user import User
from app.schemas.changelog import (
    ChangelogCommentItem,
    ChangelogCommentListResponse,
    ChangelogItem,
    ChangelogListResponse,
    ChangelogUserInfo,
    CreateCommentRequest,
    CreateCommentResponse,
)

router = APIRouter()


@router.get("", response_model=ChangelogListResponse)
async def get_changelogs(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """Get published changelogs with cursor-based pagination"""
    # Build query
    query = (
        db.query(Changelog)
        .filter(Changelog.isPublished == True)
        .order_by(Changelog.publishedAt.desc(), Changelog.createdAt.desc())
    )

    # Apply cursor
    if cursor:
        cursor_item = db.query(Changelog).filter(Changelog.id == cursor).first()
        if cursor_item:
            query = query.filter(
                (Changelog.publishedAt < cursor_item.publishedAt)
                | (
                    (Changelog.publishedAt == cursor_item.publishedAt)
                    & (Changelog.id < cursor_item.id)
                )
            )

    # Get items
    items = query.limit(limit + 1).all()

    # Determine next cursor
    has_more = len(items) > limit
    if has_more:
        items = items[:limit]
    next_cursor = items[-1].id if has_more and items else None

    # Get comment counts
    changelog_ids = [item.id for item in items]
    comment_counts = {}
    if changelog_ids:
        counts = (
            db.query(ChangelogComment.changelogId, func.count(ChangelogComment.id).label("count"))
            .filter(ChangelogComment.changelogId.in_(changelog_ids))
            .group_by(ChangelogComment.changelogId)
            .all()
        )
        comment_counts = {c.changelogId: c.count for c in counts}

    # Build response
    changelogs = [
        ChangelogItem(
            id=item.id,
            version=item.version,
            title=item.title,
            content=item.content,
            publishedAt=item.publishedAt,
            commentCount=comment_counts.get(item.id, 0),
        )
        for item in items
    ]

    return ChangelogListResponse(changelogs=changelogs, nextCursor=next_cursor)


@router.get("/{changelog_id}/comments", response_model=ChangelogCommentListResponse)
async def get_comments(
    changelog_id: str,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Get comments for a changelog with cursor-based pagination"""
    # Verify changelog exists
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    # Build query
    query = (
        db.query(ChangelogComment)
        .options(joinedload(ChangelogComment.user))
        .filter(ChangelogComment.changelogId == changelog_id)
        .order_by(ChangelogComment.createdAt.asc())
    )

    # Apply cursor
    if cursor:
        cursor_item = db.query(ChangelogComment).filter(ChangelogComment.id == cursor).first()
        if cursor_item:
            query = query.filter(ChangelogComment.createdAt > cursor_item.createdAt)

    # Get items
    items = query.limit(limit + 1).all()

    # Determine next cursor
    has_more = len(items) > limit
    if has_more:
        items = items[:limit]
    next_cursor = items[-1].id if has_more and items else None

    # Build response
    comments = [
        ChangelogCommentItem(
            id=item.id,
            content=item.content,
            createdAt=item.createdAt,
            user=ChangelogUserInfo(
                name=item.user.name if item.user else "Unknown",
                image=item.user.image if item.user else None,
            ),
        )
        for item in items
    ]

    return ChangelogCommentListResponse(comments=comments, nextCursor=next_cursor)


@router.post("/{changelog_id}/comments", response_model=CreateCommentResponse)
async def create_comment(
    changelog_id: str,
    request: CreateCommentRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a comment on a changelog (requires authentication)"""
    # Verify changelog exists
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    # Create comment
    comment = ChangelogComment(
        changelogId=changelog_id, userId=current_user.id, content=request.content
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)

    return CreateCommentResponse(
        comment=ChangelogCommentItem(
            id=comment.id,
            content=comment.content,
            createdAt=comment.createdAt,
            user=ChangelogUserInfo(name=current_user.name, image=current_user.image),
        )
    )
