from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload

from app.core.logger import logger
from app.database import get_db
from app.dependencies import get_current_active_user
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.pinned_folder import PinnedFolder
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreate,
    ConversationImportRequest,
    ConversationImportResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdate,
    MoveToFolderRequest,
    PinnedConversationResponse,
)
from app.schemas.message import MessageCreate, MessageResponse
from app.schemas.pinned_folder import PinnedFolderConversation, PinnedFolderResponse

router = APIRouter()


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    cursor: Optional[str] = Query(None, description="Cursor for pagination"),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List conversations for current user with cursor-based pagination"""
    query = (
        db.query(Conversation)
        .filter(
            Conversation.userId == current_user.id,
            Conversation.isPinned == False,  # 排除置顶对话
        )
        .order_by(Conversation.updatedAt.desc())
    )

    if cursor:
        # Cursor is the conversation id
        cursor_conv = db.query(Conversation).filter(Conversation.id == cursor).first()
        if cursor_conv:
            query = query.filter(Conversation.updatedAt < cursor_conv.updatedAt)

    conversations = query.limit(limit + 1).all()

    next_cursor = None
    if len(conversations) > limit:
        next_cursor = conversations[limit - 1].id
        conversations = conversations[:limit]

    return ConversationListResponse(
        conversations=[ConversationResponse.model_validate(c) for c in conversations],
        nextCursor=next_cursor,
    )


@router.get("/search", response_model=List[ConversationResponse])
async def search_conversations(
    q: str = Query(..., min_length=1, description="搜索关键词"),
    limit: int = Query(50, ge=1, le=100, description="最大返回数量"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """按标题模糊搜索对话"""
    conversations = (
        db.query(Conversation)
        .filter(
            Conversation.userId == current_user.id,
            Conversation.title.ilike(f"%{q}%"),
        )
        .order_by(Conversation.updatedAt.desc())
        .limit(limit)
        .all()
    )

    return [ConversationResponse.model_validate(c) for c in conversations]


class PinnedListResponse(BaseModel):
    folders: List[PinnedFolderResponse]
    conversations: List[PinnedConversationResponse]
    nextCursor: Optional[str] = None
    hasMore: bool = False


@router.get("/pinned", response_model=PinnedListResponse)
async def list_pinned_conversations(
    cursor: Optional[str] = Query(None, description="Cursor for pagination"),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """获取置顶对话列表（包含文件夹）"""
    # 使用 selectinload 预加载所有文件夹的对话，避免 N+1 查询问题
    folders = (
        db.query(PinnedFolder)
        .options(selectinload(PinnedFolder.conversations))
        .filter(PinnedFolder.userId == current_user.id)
        .order_by(PinnedFolder.createdAt.asc())
        .all()
    )

    folder_responses = []
    for folder in folders:
        # 在 Python 中过滤和排序预加载的对话
        # 只包含置顶对话，按 updatedAt 降序排序
        pinned_convs = sorted(
            [c for c in folder.conversations if c.isPinned],
            key=lambda c: c.updatedAt,
            reverse=True,
        )
        folder_responses.append(
            PinnedFolderResponse(
                id=folder.id,
                name=folder.name,
                conversations=[
                    PinnedFolderConversation(id=c.id, title=c.title, updatedAt=c.updatedAt)
                    for c in pinned_convs
                ],
                createdAt=folder.createdAt,
                updatedAt=folder.updatedAt,
            )
        )

    # 获取顶层置顶对话（不在任何文件夹中）
    query = (
        db.query(Conversation)
        .filter(
            Conversation.userId == current_user.id,
            Conversation.isPinned == True,
            Conversation.folderId == None,
        )
        .order_by(Conversation.pinnedAt.desc())
    )

    if cursor:
        cursor_conv = db.query(Conversation).filter(Conversation.id == cursor).first()
        if cursor_conv and cursor_conv.pinnedAt:
            query = query.filter(Conversation.pinnedAt < cursor_conv.pinnedAt)

    conversations = query.limit(limit + 1).all()

    next_cursor = None
    has_more = len(conversations) > limit
    if has_more:
        next_cursor = conversations[limit - 1].id
        conversations = conversations[:limit]

    return PinnedListResponse(
        folders=folder_responses,
        conversations=[
            PinnedConversationResponse(
                id=c.id,
                title=c.title,
                pinnedAt=c.pinnedAt,
                folderId=c.folderId,
            )
            for c in conversations
        ],
        nextCursor=next_cursor,
        hasMore=has_more,
    )


@router.post(
    "/import", response_model=ConversationImportResponse, status_code=status.HTTP_201_CREATED
)
async def import_conversation(
    request: ConversationImportRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    批量导入对话消息

    支持分批导入大量消息，首次导入会创建新对话，后续批次追加消息到同一对话。
    """
    logger.info(
        f"Import request: batch {request.batchIndex + 1}/{request.totalBatches}, "
        f"messages: {len(request.messages)}, conversation_id: {request.conversationId}"
    )

    try:
        # 首次导入：创建新对话
        if request.batchIndex == 0 and not request.conversationId:
            conversation = Conversation(
                userId=current_user.id,
                title=request.title or "导入的对话",
            )
            db.add(conversation)
            db.flush()  # 获取 ID 但不提交
            conversation_id = conversation.id
            logger.info(f"Created new conversation: {conversation_id}")
        else:
            # 后续批次：验证对话存在且属于当前用户
            conversation_id = request.conversationId
            if not conversation_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="后续批次必须提供 conversationId",
                )

            conversation = (
                db.query(Conversation)
                .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
                .first()
            )

            if not conversation:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="对话不存在或无权访问"
                )

        # 批量创建消息
        imported_count = 0
        for msg_data in request.messages:
            message = Message(
                conversationId=conversation_id,
                role=msg_data.role,
                content=msg_data.content,
                reasoning=msg_data.reasoning,
            )
            db.add(message)
            imported_count += 1

        db.commit()

        logger.info(
            f"Import batch {request.batchIndex + 1} completed: "
            f"{imported_count} messages imported to conversation {conversation_id}"
        )

        return ConversationImportResponse(
            conversationId=conversation_id, imported=imported_count, batchIndex=request.batchIndex
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Import failed: {str(e)}", exc_info=True)
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"导入失败: {str(e)}"
        )


@router.post("", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Create a new conversation"""
    conversation = Conversation(
        userId=current_user.id,
        title=request.title or "默认对话",
        modelId=request.modelId,
        systemMessage=request.systemMessage,
        promptId=request.promptId,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return ConversationResponse.model_validate(conversation)


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get a specific conversation"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    return ConversationResponse.model_validate(conversation)


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: str,
    request: ConversationUpdate,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Update a conversation"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    update_data = request.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(conversation, key, value)

    db.commit()
    db.refresh(conversation)

    return ConversationResponse.model_validate(conversation)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Delete a conversation and its messages"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # TODO: Clean up OSS images if any
    db.delete(conversation)
    db.commit()


@router.patch("/{conversation_id}/pin", response_model=ConversationResponse)
async def pin_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """置顶对话"""
    from datetime import datetime

    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    conversation.isPinned = True
    conversation.pinnedAt = datetime.utcnow()

    db.commit()
    db.refresh(conversation)

    return ConversationResponse.model_validate(conversation)


@router.patch("/{conversation_id}/unpin", response_model=ConversationResponse)
async def unpin_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """取消置顶对话"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    conversation.isPinned = False
    conversation.pinnedAt = None
    conversation.folderId = None

    db.commit()
    db.refresh(conversation)

    return ConversationResponse.model_validate(conversation)


@router.patch("/{conversation_id}/move", response_model=ConversationResponse)
async def move_conversation(
    conversation_id: str,
    request: MoveToFolderRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """移动对话到文件夹或移出到顶层"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    if not conversation.isPinned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only pinned conversations can be moved to folders",
        )

    # 验证文件夹存在且属于当前用户
    if request.folderId is not None:
        folder = (
            db.query(PinnedFolder)
            .filter(PinnedFolder.id == request.folderId, PinnedFolder.userId == current_user.id)
            .first()
        )
        if not folder:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found")

    conversation.folderId = request.folderId

    db.commit()
    db.refresh(conversation)

    return ConversationResponse.model_validate(conversation)


class MessagesListResponse(BaseModel):
    messages: List[MessageResponse]
    nextCursor: Optional[str] = None
    hasMore: bool = False


class SaveMessagesRequest(BaseModel):
    messages: List[MessageCreate]


@router.get("/{conversation_id}/messages", response_model=MessagesListResponse)
async def list_messages(
    conversation_id: str,
    cursor: Optional[str] = Query(None, description="ISO timestamp cursor for pagination"),
    limit: int = Query(20, ge=1, le=100, description="Number of messages to return"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get messages for a conversation with cursor-based pagination.

    - Without cursor: Returns the latest N messages (newest at the end)
    - With cursor: Returns N messages older than the cursor timestamp
    """
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # Build query
    query = db.query(Message).filter(Message.conversationId == conversation_id)

    if cursor:
        # Parse ISO timestamp cursor and get messages older than it
        from datetime import datetime

        try:
            cursor_time = datetime.fromisoformat(cursor.replace("Z", "+00:00"))
            query = query.filter(Message.createdAt < cursor_time)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid cursor format"
            )

    # Get limit + 1 to check if there are more messages
    # Order by createdAt DESC to get the most recent N messages (or N before cursor)
    messages = query.order_by(Message.createdAt.desc()).limit(limit + 1).all()

    # Check if there are more messages
    has_more = len(messages) > limit
    if has_more:
        messages = messages[:limit]

    # Reverse to get chronological order (oldest first)
    messages = list(reversed(messages))

    # Calculate next cursor (timestamp of the oldest message in current batch)
    next_cursor = None
    if has_more and messages:
        next_cursor = messages[0].createdAt.isoformat()

    return MessagesListResponse(
        messages=[MessageResponse.model_validate(m) for m in messages],
        nextCursor=next_cursor,
        hasMore=has_more,
    )


@router.delete("/{conversation_id}/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(
    conversation_id: str,
    message_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Delete a single message from a conversation"""
    # Verify conversation exists and belongs to user
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # Find and delete the message
    message = (
        db.query(Message)
        .filter(Message.id == message_id, Message.conversationId == conversation_id)
        .first()
    )

    if not message:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")

    db.delete(message)
    db.commit()


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def save_messages(
    conversation_id: str,
    request: SaveMessagesRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Save messages to a conversation"""
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.userId == current_user.id)
        .first()
    )

    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # 过滤掉已存在的消息，避免重复插入
    incoming_ids = [msg.id for msg in request.messages if msg.id]
    existing_ids = set()
    if incoming_ids:
        existing_rows = db.query(Message.id).filter(Message.id.in_(incoming_ids)).all()
        existing_ids = {row.id for row in existing_rows}

    saved_messages = []
    for msg_data in request.messages:
        # 跳过已存在的消息
        if msg_data.id and msg_data.id in existing_ids:
            continue

        # Handle content - convert list to string if needed
        content = msg_data.content
        if isinstance(content, list):
            # Extract text from content parts
            text_parts = []
            for part in content:
                if hasattr(part, "text"):
                    text_parts.append(part.text)
                elif isinstance(part, dict) and part.get("type") == "text":
                    text_parts.append(part.get("text", ""))
            content = "\n".join(text_parts)

        # 如果前端提供了 id 则使用，否则后端自动生成
        message_kwargs = {
            "conversationId": conversation_id,
            "role": msg_data.role,
            "content": content,
            "reasoning": msg_data.reasoning,
            "model": msg_data.model,
            "attachments": msg_data.attachments,
            "toolCalls": msg_data.toolCalls,
            "inputTokens": msg_data.inputTokens,
            "outputTokens": msg_data.outputTokens,
        }
        if msg_data.id:
            message_kwargs["id"] = msg_data.id
        message = Message(**message_kwargs)
        db.add(message)
        saved_messages.append(message)

    # Update conversation's modelId if provided
    if request.messages and request.messages[-1].model:
        conversation.modelId = request.messages[-1].model

    db.commit()
    for msg in saved_messages:
        db.refresh(msg)

    return [MessageResponse.model_validate(m) for m in saved_messages]
