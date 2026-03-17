from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_admin_user
from app.models.changelog import Changelog, ChangelogComment
from app.models.user import User
from app.schemas.changelog import ChangelogAdminItem, ChangelogCreate, ChangelogUpdate

router = APIRouter()


@router.get("", response_model=List[ChangelogAdminItem])
async def list_all_changelogs(
    admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """List all changelogs including unpublished (admin only)"""
    changelogs = db.query(Changelog).order_by(Changelog.createdAt.desc()).all()

    # Get comment counts
    comment_counts = dict(
        db.query(ChangelogComment.changelogId, func.count(ChangelogComment.id))
        .group_by(ChangelogComment.changelogId)
        .all()
    )

    result = []
    for changelog in changelogs:
        item = ChangelogAdminItem(
            id=changelog.id,
            version=changelog.version,
            title=changelog.title,
            content=changelog.content,
            isPublished=changelog.isPublished,
            publishedAt=changelog.publishedAt,
            commentCount=comment_counts.get(changelog.id, 0),
            createdAt=changelog.createdAt,
            updatedAt=changelog.updatedAt,
        )
        result.append(item)

    return result


@router.post("", response_model=ChangelogAdminItem, status_code=status.HTTP_201_CREATED)
async def create_changelog(
    request: ChangelogCreate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Create a new changelog (admin only)"""
    changelog = Changelog(
        version=request.version,
        title=request.title,
        content=request.content,
        isPublished=request.isPublished,
        publishedAt=datetime.utcnow() if request.isPublished else None,
    )
    db.add(changelog)
    db.commit()
    db.refresh(changelog)

    return ChangelogAdminItem(
        id=changelog.id,
        version=changelog.version,
        title=changelog.title,
        content=changelog.content,
        isPublished=changelog.isPublished,
        publishedAt=changelog.publishedAt,
        commentCount=0,
        createdAt=changelog.createdAt,
        updatedAt=changelog.updatedAt,
    )


@router.patch("/{changelog_id}", response_model=ChangelogAdminItem)
async def update_changelog(
    changelog_id: str,
    request: ChangelogUpdate,
    admin_user: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    """Update a changelog (admin only)"""
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    update_data = request.model_dump(exclude_unset=True)

    # Handle publish state change
    if "isPublished" in update_data:
        if update_data["isPublished"] and not changelog.isPublished:
            # Publishing: set publishedAt
            changelog.publishedAt = datetime.utcnow()
        elif not update_data["isPublished"]:
            # Unpublishing: clear publishedAt
            changelog.publishedAt = None

    for key, value in update_data.items():
        setattr(changelog, key, value)

    db.commit()
    db.refresh(changelog)

    # Get comment count
    comment_count = (
        db.query(func.count(ChangelogComment.id))
        .filter(ChangelogComment.changelogId == changelog_id)
        .scalar()
        or 0
    )

    return ChangelogAdminItem(
        id=changelog.id,
        version=changelog.version,
        title=changelog.title,
        content=changelog.content,
        isPublished=changelog.isPublished,
        publishedAt=changelog.publishedAt,
        commentCount=comment_count,
        createdAt=changelog.createdAt,
        updatedAt=changelog.updatedAt,
    )


@router.delete("/{changelog_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_changelog(
    changelog_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Delete a changelog and its comments (admin only)"""
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    db.delete(changelog)
    db.commit()


@router.post("/{changelog_id}/publish", response_model=ChangelogAdminItem)
async def publish_changelog(
    changelog_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Publish a changelog (admin only)"""
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    changelog.isPublished = True
    changelog.publishedAt = datetime.utcnow()
    db.commit()
    db.refresh(changelog)

    # Get comment count
    comment_count = (
        db.query(func.count(ChangelogComment.id))
        .filter(ChangelogComment.changelogId == changelog_id)
        .scalar()
        or 0
    )

    return ChangelogAdminItem(
        id=changelog.id,
        version=changelog.version,
        title=changelog.title,
        content=changelog.content,
        isPublished=changelog.isPublished,
        publishedAt=changelog.publishedAt,
        commentCount=comment_count,
        createdAt=changelog.createdAt,
        updatedAt=changelog.updatedAt,
    )


@router.post("/{changelog_id}/unpublish", response_model=ChangelogAdminItem)
async def unpublish_changelog(
    changelog_id: str, admin_user: User = Depends(get_admin_user), db: Session = Depends(get_db)
):
    """Unpublish a changelog (admin only)"""
    changelog = db.query(Changelog).filter(Changelog.id == changelog_id).first()
    if not changelog:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Changelog not found")

    changelog.isPublished = False
    changelog.publishedAt = None
    db.commit()
    db.refresh(changelog)

    # Get comment count
    comment_count = (
        db.query(func.count(ChangelogComment.id))
        .filter(ChangelogComment.changelogId == changelog_id)
        .scalar()
        or 0
    )

    return ChangelogAdminItem(
        id=changelog.id,
        version=changelog.version,
        title=changelog.title,
        content=changelog.content,
        isPublished=changelog.isPublished,
        publishedAt=changelog.publishedAt,
        commentCount=comment_count,
        createdAt=changelog.createdAt,
        updatedAt=changelog.updatedAt,
    )
