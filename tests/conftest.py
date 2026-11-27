from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import fake_config_yaml

from app.config_loader import ClubConfig, parse_config


@pytest.fixture
def fake_yaml() -> str:
    return fake_config_yaml()


@pytest.fixture
def club(fake_yaml: str) -> ClubConfig:
    return parse_config(fake_yaml)


@pytest.fixture
def fake_config_file(tmp_path: Path, fake_yaml: str) -> Path:
    p = tmp_path / "yk.yaml"
    p.write_text(fake_yaml, encoding="utf-8")
    return p
