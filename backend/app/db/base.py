from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Future mapped models register their tables on Base.metadata."""
