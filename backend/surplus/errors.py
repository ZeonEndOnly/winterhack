"""Errors the API turns into a plain message for the user."""
from __future__ import annotations


class BadRequest(Exception):
    """The request can't be accepted. The text is shown to the user (HTTP 400)."""


class Conflict(Exception):
    """Someone else changed the same rescue first (HTTP 409)."""
