"""Pydantic models for QuickNote API request/response schemas."""

from typing import List

from pydantic import BaseModel, Field


# --- Menu ---

class MenuItem(BaseModel):
    """A single item on the menu."""
    name: str
    price: int


class MenuResponse(BaseModel):
    """Response for GET /api/menu."""
    items: List[MenuItem]
    frequently_ordered: List[MenuItem] = Field(default_factory=list)


# --- Order items ---

class OrderItem(BaseModel):
    """A line item in an order (matched to a menu entry)."""
    name: str
    quantity: int
    price: int
    total: int


# --- Transcription ---

class TranscribeResponse(BaseModel):
    """Response for POST /api/transcribe."""
    transcript: str
    items: List[OrderItem]


# --- Orders ---

class OrderCreate(BaseModel):
    """Request body for POST /api/orders."""
    items: List[OrderItem]


class Order(BaseModel):
    """A persisted order returned from the API."""
    id: int
    items: List[OrderItem]
    total: int
    created_at: str


class OrderListResponse(BaseModel):
    """Response for GET /api/orders."""
    orders: List[Order]
