import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    secret: bytes
    page_size: int
    token_ttl: int

    @classmethod
    def from_env(cls, env=os.environ):
        return cls(
            secret=env["APP_SECRET"].encode(),
            page_size=int(env.get("APP_PAGE_SIZE", "20")),
            token_ttl=int(env.get("APP_TOKEN_TTL", "3600")),
        )
