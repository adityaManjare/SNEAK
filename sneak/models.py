from sqlalchemy import Column, DateTime, Integer, String
from sqlalchemy.sql import func

from sneak.database import Base


class WebPage(Base):
    __tablename__ = "WebPages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    url = Column(String, index=True, nullable=False)
    title = Column(String, index=True, nullable=False)
    body = Column(String, nullable=False)
    crawled_at = Column(DateTime(timezone=True), server_default=func.now())
