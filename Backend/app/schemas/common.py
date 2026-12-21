from pydantic import BaseModel
class Message(BaseModel): message: str
class Page(BaseModel): items: list; total: int; limit: int; offset: int
