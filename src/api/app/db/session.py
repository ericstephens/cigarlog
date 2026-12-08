from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session

from app.auth.middleware import apply_identity_on_begin
from app.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_pre_ping=True,
)


class RLSSession(Session):
    """Sync session behind each AsyncSession; re-applies the RLS identity
    (if one is stored in session.info) at the start of every transaction."""


event.listen(RLSSession, "after_begin", apply_identity_on_begin)


AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    sync_session_class=RLSSession,
    expire_on_commit=False,
    autoflush=False,
)
