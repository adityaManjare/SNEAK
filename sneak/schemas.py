from pydantic import BaseModel, Field


class CrawlRequest(BaseModel):
    url: str
    depth: int = Field(default=1, ge=1)
