"""Shared invoice fixtures. All parties, OIBs and the IBAN are invented."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def invoice_standard() -> dict:
    return load_fixture("invoice_standard.json")


@pytest.fixture
def invoice_multi() -> dict:
    return load_fixture("invoice_multi_vat.json")


@pytest.fixture
def invoice_copy(invoice_standard) -> dict:
    return copy.deepcopy(invoice_standard)
