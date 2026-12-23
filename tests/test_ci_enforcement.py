import importlib.util

import pytest


def test_gateway_extra_installed():
    if importlib.util.find_spec("httpx") is None:
        pytest.fail("The 'gateway' extra (httpx) is required but not installed.")


def test_litellm_extra_installed():
    if importlib.util.find_spec("litellm") is None:
        pytest.fail("The 'litellm' extra (litellm) is required but not installed.")
