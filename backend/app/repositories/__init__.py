"""Restricted, least-privilege data access layer for the AI agent.

The LLM-facing tools and graph nodes never receive a raw SQLAlchemy session or
unrestricted ORM access — only these narrow repositories.
"""

from .catalog_repo import ReadOnlyCatalogRepo
from .conversation_repo import ScopedConversationRepo
from .lead_repo import ALLOWED_LEAD_FIELDS, ScopedLeadRepo
from .session_repo import ScopedSessionRepo
from .showroom_repo import ReadOnlyShowroomRepo

__all__ = [
    "ALLOWED_LEAD_FIELDS",
    "ReadOnlyCatalogRepo",
    "ReadOnlyShowroomRepo",
    "ScopedConversationRepo",
    "ScopedLeadRepo",
    "ScopedSessionRepo",
]
