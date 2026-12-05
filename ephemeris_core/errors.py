# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Pavel Ylänne

"""Errors with stable machine-readable codes."""


class CoreError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, object] | None = None, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status = status
