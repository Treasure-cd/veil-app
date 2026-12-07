from contextvars import ContextVar

_request_id_var: ContextVar[str | None] = ContextVar("veil_request_id", default=None)


def get_request_id() -> str | None:
    """Return the active correlation request ID for the current async task."""
    return _request_id_var.get()


def set_request_id(request_id: str | None) -> object:
    """Bind a correlation request ID for the current async task."""
    return _request_id_var.set(request_id)


def reset_request_id(token: object) -> None:
    """Restore the previous correlation request ID token."""
    _request_id_var.reset(token)  # type: ignore[arg-type]
