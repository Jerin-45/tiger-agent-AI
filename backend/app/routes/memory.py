"""Persistent personal memory API routes for TIGER AI."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.database import (
    MEMORY_CATEGORIES,
    create_memory_item,
    delete_memory_item,
    list_memory_items,
    retrieve_relevant_memories,
    search_conversation_history,
    update_memory_item,
)
from app.security import verify_local_request

router = APIRouter(prefix="/api/memory", tags=["memory"])

MemoryCategory = Literal[
    "preference", "client", "project", "task", "execution_result"
]


class MemoryCreateRequest(BaseModel):
    category: MemoryCategory
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=8000)
    tags: str = Field(default="", max_length=200)
    status: str = Field(default="active", max_length=32)


class MemoryUpdateRequest(BaseModel):
    category: MemoryCategory | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1, max_length=8000)
    tags: str | None = Field(default=None, max_length=200)
    status: str | None = Field(default=None, max_length=32)


@router.get("/items", dependencies=[Depends(verify_local_request)])
def get_memory_items(
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=300),
) -> dict[str, Any]:
    """Search and list persistent memory items and conversation history."""
    if category and category not in MEMORY_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported category '{category}'.",
        )
    items = list_memory_items(category=category, query=q, limit=limit)
    conversations = search_conversation_history(query=q, limit=50)
    return {
        "items": items,
        "conversations": conversations,
        "categories": list(MEMORY_CATEGORIES),
    }


@router.post("/items", dependencies=[Depends(verify_local_request)])
def create_memory_endpoint(request: MemoryCreateRequest) -> dict[str, Any]:
    """Create a new sanitized personal memory item."""
    item = create_memory_item(
        category=request.category,
        title=request.title,
        content=request.content,
        tags=request.tags,
        status=request.status,
    )
    return {"item": item}


@router.put("/items/{item_id}", dependencies=[Depends(verify_local_request)])
def update_memory_endpoint(
    item_id: int, request: MemoryUpdateRequest
) -> dict[str, Any]:
    """Edit an existing personal memory item."""
    updated = update_memory_item(
        item_id,
        category=request.category,
        title=request.title,
        content=request.content,
        tags=request.tags,
        status=request.status,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory item not found.",
        )
    return {"item": updated}


@router.delete("/items/{item_id}", dependencies=[Depends(verify_local_request)])
def delete_memory_endpoint(item_id: int) -> dict[str, Any]:
    """Delete a stored memory item."""
    deleted = delete_memory_item(item_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Memory item not found.",
        )
    return {"deleted": True, "id": item_id}


@router.get("/retrieve", dependencies=[Depends(verify_local_request)])
def retrieve_memories_endpoint(
    q: str = Query(default="", max_length=500),
    limit: int = Query(default=8, ge=1, le=20),
) -> dict[str, Any]:
    """Preview relevant memories retrieved for a given conversation query."""
    return {"memories": retrieve_relevant_memories(q, limit=limit)}
