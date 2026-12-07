"""Authorization wrapper shared by explicit planners and execution adapters."""
from typing import Any

from .. import preauth


class ModelNotDispatched(preauth.PreAuthError):
    """Trusted adapter rejected admission before entering the provider call."""


class AuthorizedModel:
    def __init__(self, base: Any, key: str, preauth_id: str):
        self.base, self.key, self.preauth_id = base, key, preauth_id

    def __getattr__(self, name):
        return getattr(self.base, name)

    def bind(self, **kwargs):
        # Public model configuration must not unwrap the authorization gate.
        return AuthorizedModel(self.base.bind(**kwargs), self.key, self.preauth_id)

    def invoke(self, payload):
        try:
            reservation = preauth.reserve("model." + self.key, preauth_id=self.preauth_id, calls=1)
        except Exception as exc:
            raise ModelNotDispatched("model authorization admission failed before dispatch") from exc
        try:
            message = self.base.invoke(payload)
        except Exception:
            preauth.settle(reservation.id, outcome="unknown")
            raise
        settled = preauth.settle(reservation.id, outcome="succeeded")
        if settled is None or settled.state != preauth.SETTLED or settled.outcome != "succeeded":
            raise preauth.PreAuthError("model reservation settlement is unavailable")
        return message
