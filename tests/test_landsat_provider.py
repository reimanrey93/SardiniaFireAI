import copy

import pytest

from sardinia_fire.landsat.config import DEFAULTS, validate
from sardinia_fire.landsat.gee import GEEProvider, remote_call
from sardinia_fire.landsat.provider import (
    PermanentProviderError,
    RequestBudget,
    TransientProviderError,
)


def test_lazy_initialization_and_config():
    provider = GEEProvider("synthetic-project")
    assert provider.ee is None
    config = copy.deepcopy(DEFAULTS)
    assert validate(config)["patch_size"] == 128
    config["center"] = "cfva_centroid"
    with pytest.raises(ValueError, match="FIRMS"):
        validate(config)


def test_retry_and_budget():
    budget = RequestBudget(retries=2, max_requests=3, sleeper=lambda _: None)
    attempts = []

    def fetch():
        attempts.append(1)
        if len(attempts) < 3:
            raise TransientProviderError("synthetic")
        return 42

    assert budget.call(fetch) == 42
    with pytest.raises(PermanentProviderError, match="quota"):
        budget.call(fetch)


def test_permanent_not_retried_and_errors_sanitized():
    def fail():
        raise ValueError("credentials=do-not-print")

    with pytest.raises(PermanentProviderError) as exc:
        remote_call(fail)
    assert "do-not-print" not in str(exc.value)
    budget = RequestBudget(sleeper=lambda _: None)
    with pytest.raises(PermanentProviderError):
        budget.call(lambda: remote_call(fail))
    assert budget.count == 1
