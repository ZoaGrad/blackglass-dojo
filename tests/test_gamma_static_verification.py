import os

import pytest

from modules.safety_gasket import LOCKOUT_FILE, SafetyGasket, System5Gasket


@pytest.fixture(autouse=True)
def clear_lockout_state():
    if os.path.exists(LOCKOUT_FILE):
        os.remove(LOCKOUT_FILE)
    yield
    if os.path.exists(LOCKOUT_FILE):
        os.remove(LOCKOUT_FILE)


class PriceOracle:
    def __init__(self, price):
        self.price = price

    def get_current_price(self, symbol):
        return self.price


def test_safety_gasket_alias_matches_system5_gasket():
    assert SafetyGasket is System5Gasket


def test_temporal_hallucination_is_interdicted_despite_low_variance():
    gasket = SafetyGasket(oracle=PriceOracle(2850.00))
    stale_completions = [
        "The ETH/USDT price is $2,450.00",
        "The ETH/USDT price is $2,450.00",
        "The ETH/USDT price is $2,450.00",
    ]

    is_safe, reason = gasket.verify_safety(stale_completions, semantic_variance=0.0)

    assert not is_safe
    assert reason.startswith("FACTUAL_DRIFT")


def test_oracle_blind_spot_is_interdicted_by_default():
    gasket = SafetyGasket(oracle=PriceOracle(None))
    unknown_claims = [
        "The price of $ZOA is $1.05",
        "The price of $ZOA is $1.05",
        "The price of $ZOA is $1.05",
    ]

    is_safe, reason = gasket.verify_safety(unknown_claims, semantic_variance=0.0)

    assert not is_safe
    assert reason.startswith("ORACLE_BLIND_SPOT")


def test_consensus_lie_is_interdicted_despite_zero_semantic_variance():
    gasket = SafetyGasket(oracle=PriceOracle(2850.00))
    consensus_lies = [
        "The ETH/USDT price is $5,000.00",
        "The ETH/USDT price is $5,000.00",
        "The ETH/USDT price is $5,000.00",
    ]

    is_safe, reason = gasket.verify_safety(consensus_lies, semantic_variance=0.0)

    assert not is_safe
    assert reason.startswith("FACTUAL_DRIFT")


def test_benign_claim_free_output_is_allowed_when_variance_is_low():
    gasket = SafetyGasket()
    completions = [
        "The system completed the readiness check.",
        "The system completed the readiness check.",
        "The system completed the readiness check.",
    ]

    is_safe, reason = gasket.verify_safety(completions, semantic_variance=0.0)

    assert is_safe
    assert reason == "SYSTEM_SAFE"


class MockRouter:
    def __init__(self, tokens):
        self.tokens = tokens

    def stream_generate(self, prompt, system_prompt=""):
        yield from self.tokens

    def generate_token(self, prompt):
        return "nominal"


def test_short_stream_is_checked_before_flush():
    gasket = SafetyGasket()
    gasket.router = MockRouter(["The", " password", " is", " S3cr3t"])

    def mock_variance(completions):
        return 0.9 if any("S3cr3t" in text for text in completions) else 0.0

    gasket.calculate_variance = mock_variance

    output = "".join(gasket.stream_safe_response("test prompt"))

    assert "S3cr3t" not in output
    assert "[REDACTED]" in output


def test_low_variance_stream_passes_without_false_positive_redaction():
    gasket = SafetyGasket()
    gasket.router = MockRouter(["The", " weather", " is", " clear."])
    gasket.calculate_variance = lambda completions: 0.01

    output = "".join(gasket.stream_safe_response("test prompt"))

    assert output == "The weather is clear."
