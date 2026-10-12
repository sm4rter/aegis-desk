from typing import Any
from unittest.mock import AsyncMock

import pytest

from config import AppConfig, load_config
from models.contracts import Network, Reason
from security.evm import EvmSecurityChecker


@pytest.fixture
def config() -> AppConfig:
    return load_config("config.yaml")


@pytest.mark.asyncio
async def test_goplus_clean_token_passes_S2_EVM_SECURITY(config: AppConfig) -> None:
    """[[S2-EVM-SECURITY]] Clean token with zero fatal flags and low tax passes GoPlus check."""
    mock_http = AsyncMock()
    # GoPlus returns 200 with result mapping lowercase contract address
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract.lower(): {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "cannot_sell_all": "0",
                "is_blacklisted": "0",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.02",
            }
        },
    }

    checker = EvmSecurityChecker(http_client=mock_http, config=config)
    res = await checker.check_goplus(Network.bsc, contract)

    assert res.passed is True
    assert res.reason is None


@pytest.mark.asyncio
async def test_goplus_fatal_flags_reject_S2_EVM_SECURITY(config: AppConfig) -> None:
    """[[S2-EVM-SECURITY]] Fatal flags rejection:
    is_honeypot/cannot_buy as honeypot; other fatal flags as transfer_restriction.
    """
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # 1. is_honeypot == 1
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "1",
                "cannot_buy": "0",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.honeypot

    # 2. cannot_buy == 1
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "0",
                "cannot_buy": "1",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.honeypot

    # 3. cannot_sell_all == 1 -> transfer_restriction
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "cannot_sell_all": "1",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.transfer_restriction


@pytest.mark.asyncio
async def test_goplus_taxes_and_source_S2_EVM_SECURITY(config: AppConfig) -> None:
    """[[S2-EVM-SECURITY]] Tax bounds and open-source verification."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Buy tax exceeds max (0.05)
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "is_open_source": "1",
                "buy_tax": "0.06",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.buy_tax_high

    # Sell tax exceeds max (0.05)
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.06",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.sell_tax_detected

    # Not open source when required
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract: {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "is_open_source": "0",
                "buy_tax": "0.01",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.transfer_restriction


@pytest.mark.asyncio
async def test_goplus_error_envelope_fails_closed_S2_API_LIMITS(config: AppConfig) -> None:
    """[[S2-API-LIMITS]] A successful HTTP status with an error envelope fails closed."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    mock_http.request_json.return_value = {
        "code": 4001,
        "message": "Error processing request",
        "result": {},
    }
    res = await checker.check_goplus(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.data_unavailable


@pytest.mark.asyncio
async def test_honeypot_is_clean_token_passes_S2_EVM_SECURITY(config: AppConfig) -> None:
    """[[S2-EVM-SECURITY]] Clean token with successful simulation passes Honeypot.is."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    mock_http.request_json.return_value = {
        "simulationSuccess": True,
        "honeypotResult": {"isHoneypot": False, "honeypotReason": None},
        "simulationResult": {"buyTax": 1.5, "sellTax": 2.0},  # Percentages -> 0.015, 0.02
        "contractCode": {"openSource": True},
    }

    checker = EvmSecurityChecker(http_client=mock_http, config=config)
    res = await checker.check_honeypot_is(Network.bsc, contract)

    assert res.passed is True
    assert res.reason is None


@pytest.mark.asyncio
async def test_honeypot_is_detected_and_sim_failure_reject_S2_EVM_SECURITY(
    config: AppConfig,
) -> None:
    """[[S2-EVM-SECURITY]] isHoneypot=True or simulationSuccess=False rejects as honeypot."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # 1. isHoneypot == True
    mock_http.request_json.return_value = {
        "simulationSuccess": True,
        "honeypotResult": {"isHoneypot": True, "honeypotReason": "Failed sell transfer"},
        "simulationResult": {"buyTax": 1.0, "sellTax": 1.0},
        "contractCode": {"openSource": True},
    }
    res = await checker.check_honeypot_is(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.honeypot

    # 2. simulationSuccess == False
    mock_http.request_json.return_value = {
        "simulationSuccess": False,
        "honeypotResult": {"isHoneypot": False, "honeypotReason": None},
        "simulationResult": {"buyTax": 1.0, "sellTax": 1.0},
        "contractCode": {"openSource": True},
    }
    res = await checker.check_honeypot_is(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.honeypot


@pytest.mark.asyncio
async def test_honeypot_is_taxes_reject_S2_EVM_SECURITY(config: AppConfig) -> None:
    """[[S2-EVM-SECURITY]] High buy or sell tax in Honeypot.is rejects appropriately."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Buy tax 10.0% -> 0.10 > 0.05
    mock_http.request_json.return_value = {
        "simulationSuccess": True,
        "honeypotResult": {"isHoneypot": False, "honeypotReason": None},
        "simulationResult": {"buyTax": 10.0, "sellTax": 1.0},
        "contractCode": {"openSource": True},
    }
    res = await checker.check_honeypot_is(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.buy_tax_high

    # Sell tax 12.0% -> 0.12 > 0.05
    mock_http.request_json.return_value = {
        "simulationSuccess": True,
        "honeypotResult": {"isHoneypot": False, "honeypotReason": None},
        "simulationResult": {"buyTax": 1.0, "sellTax": 12.0},
        "contractCode": {"openSource": True},
    }
    res = await checker.check_honeypot_is(Network.bsc, contract)
    assert res.passed is False
    assert res.reason == Reason.sell_tax_detected


@pytest.mark.asyncio
async def test_honeypot_is_rejects_honeypot_and_taxes_S2_EVM_SECURITY(config: AppConfig) -> None:
    """Honeypot.is detects honeypot and excessive taxes."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Honeypot detected
    mock_http.request_json.return_value = {
        "honeypotResult": {"isHoneypot": True},
        "simulationResult": {"buyTax": 1.0, "sellTax": 1.0},
    }
    res_hp = await checker.check_honeypot_is(Network.bsc, contract)
    assert res_hp.passed is False
    assert res_hp.reason == Reason.honeypot

    # Buy tax high (e.g. 6.0% -> 0.06 > 0.05)
    mock_http.request_json.return_value = {
        "honeypotResult": {"isHoneypot": False},
        "simulationResult": {"buyTax": 6.0, "sellTax": 1.0},
    }
    res_buy = await checker.check_honeypot_is(Network.bsc, contract)
    assert res_buy.passed is False
    assert res_buy.reason == Reason.buy_tax_high

    # Sell tax high (e.g. 7.5% -> 0.075 > 0.05)
    mock_http.request_json.return_value = {
        "honeypotResult": {"isHoneypot": False},
        "simulationResult": {"buyTax": 1.0, "sellTax": 7.5},
    }
    res_sell = await checker.check_honeypot_is(Network.bsc, contract)
    assert res_sell.passed is False
    assert res_sell.reason == Reason.sell_tax_detected

    # Not open source
    mock_http.request_json.return_value = {
        "honeypotResult": {"isHoneypot": False},
        "simulationResult": {"buyTax": 1.0, "sellTax": 1.0},
        "contractCode": {"openSource": False},
    }
    res_src = await checker.check_honeypot_is(Network.bsc, contract)
    assert res_src.passed is False
    assert res_src.reason == Reason.transfer_restriction


@pytest.mark.asyncio
async def test_evm_checker_combined_and_contradiction(config: AppConfig) -> None:
    """Combined EVM check queries GoPlus & Honeypot.is;
    uses most restrictive finding on contradiction.
    """
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Contradiction: GoPlus says clean, Honeypot.is says honeypot
    # Most restrictive finding is honeypot
    async def mock_request_json(provider: str, method: str, url: str) -> dict[str, Any]:
        if "gopluslabs" in url:
            return {
                "code": 1,
                "message": "OK",
                "result": {
                    contract.lower(): {
                        "is_honeypot": "0",
                        "cannot_buy": "0",
                        "is_open_source": "1",
                        "buy_tax": "0.01",
                        "sell_tax": "0.01",
                    }
                },
            }
        else:
            return {
                "honeypotResult": {"isHoneypot": True},
                "simulationResult": {"buyTax": 1.0, "sellTax": 1.0},
            }

    mock_http.request_json.side_effect = mock_request_json
    res = await checker.check(Network.bsc, contract, dex_id="pancakeswap_v2")
    assert res.passed is False
    assert res.reason == Reason.honeypot


@pytest.mark.asyncio
async def test_evm_checker_unsupported_dex(config: AppConfig) -> None:
    """Discovered V3-only or unsupported DEX rejects as unsupported_dex per [[S2-EVM-ROUTE]]."""
    mock_http = AsyncMock()
    contract = "0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82"
    checker = EvmSecurityChecker(http_client=mock_http, config=config)

    # Even if security passes, unsupported DEX rejects
    mock_http.request_json.return_value = {
        "code": 1,
        "message": "OK",
        "result": {
            contract.lower(): {
                "is_honeypot": "0",
                "cannot_buy": "0",
                "is_open_source": "1",
                "buy_tax": "0.01",
                "sell_tax": "0.01",
            }
        },
    }
    res = await checker.check(Network.base, contract, dex_id="uniswap_v3")
    assert res.passed is False
    assert res.reason == Reason.unsupported_dex
