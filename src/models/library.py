"""
ICP Library models - pre-built and user-saved ICP personas.
"""

from typing import Optional
from pydantic import BaseModel, Field
from .icp import ICPProfile


class LibraryICP(BaseModel):
    """A saved ICP in the library with metadata."""
    id: str
    vertical: str = Field(description="Industry vertical: 'saas', 'ecommerce', 'b2b_enterprise', 'developer_tools', 'custom'")
    tags: list[str] = Field(default_factory=list)
    is_preset: bool = Field(default=False, description="True for Numi pre-built presets")
    created_at: str
    profile: ICPProfile


class SaveICPRequest(BaseModel):
    """Save an ICP to the shared workspace library."""
    profile: ICPProfile
    vertical: str = Field(default="custom")
    tags: list[str] = Field(default_factory=list)


class LibraryListResponse(BaseModel):
    icps: list[LibraryICP]
    total: int
