"""Freeze / maintenance state shared by every process through Redis.

Keys (all namespaced with switch:):
  switch:freeze       "1" while the rehearsal (pre-production) environment is frozen
  switch:maintenance  "1" while the workbench maintenance page is up
  switch:route        the image tag the gateway currently routes to
"""
import os

import redis

FREEZE = "switch:freeze"
MAINTENANCE = "switch:maintenance"
ROUTE = "switch:route"

_client = None


def redis_client() -> "redis.Redis":
    global _client
    if _client is None:
        url = os.environ.get("REDIS_URL", "redis://127.0.0.1:6390/0")
        _client = redis.Redis.from_url(url, decode_responses=True, socket_timeout=3)
    return _client


def is_on(key: str) -> bool:
    return redis_client().get(key) == "1"


def set_flag(key: str, on: bool) -> None:
    client = redis_client()
    if on:
        client.set(key, "1")
    else:
        client.delete(key)


def get_route() -> str | None:
    return redis_client().get(ROUTE)


def set_route(tag: str) -> None:
    redis_client().set(ROUTE, tag)
