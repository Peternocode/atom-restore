"""Property-based tests (spec E.15, ADR-0014): Hypothesis, from the virtual environment of development. Without it
every module here is skipped, so the unit tests still run on a bare Python (4.3).

    ~/.venvs/smartsnap-dev/bin/python -m unittest discover -s tests/prop -t tests     the hook's profile
    HYPOTHESIS_PROFILE=thorough ~/.venvs/smartsnap-dev/bin/python -m unittest discover -s tests/prop -t tests

The profile `hook` is deterministic and small, so a commit is never refused by chance; `thorough` draws new cases.
"""
import os

try:
    from hypothesis import HealthCheck, settings
except ImportError:  # the modules raise SkipTest themselves
    settings = None

if settings is not None:
    common = dict(database=None, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    settings.register_profile("hook", max_examples=25, derandomize=True, **common)
    settings.register_profile("thorough", max_examples=500, **common)
    settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "hook"))
