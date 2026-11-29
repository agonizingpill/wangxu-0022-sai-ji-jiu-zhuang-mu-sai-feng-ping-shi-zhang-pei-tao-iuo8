"""Route the paired-gauge prediction to the backend worker."""
from core.errors import DomainError
from domain.compatibility_trials import screen


def run(conn, kind, payload):
    if kind == "predict_cork_pull":
        return screen(conn, payload["code"])
    raise DomainError(422, "Unknown cork qualification worker task")
