# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Runtime configuration, read from environment variables only."""

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    api_key: str
    source_url: str
    ephemeris_path: str


def get_settings() -> Settings:
    path = Path(os.environ.get("SWISS_EPHEMERIS_PATH") or "ephe")
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return Settings(
        api_key=os.environ.get("CORE_API_KEY", "").strip(),
        source_url=os.environ.get("AGPL_SOURCE_URL", "").strip(),
        ephemeris_path=str(path),
    )
