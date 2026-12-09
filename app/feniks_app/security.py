"""Punkt zaczepienia uwierzytelniania.

US-12 (Security Engineer) wprowadzi klucze API z zakresami (`X-API-Key`, tabela `api_clients`,
401/403, odmowy w logach). Do tego czasu `require_scope` niczego nie wymusza, ale każdy
endpoint już deklaruje potrzebny zakres (`orders:read`, `orders:write`), więc US-12 sprowadza się
do podmiany tej jednej funkcji. Do czasu US-12 usługa NIE jest zabezpieczona kluczami —
wolno ją wystawiać wyłącznie w sieci laboratoryjnej.
"""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Request


def require_scope(scope: str) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        request.state.required_scope = scope  # trafia do logu dostępu

    return dependency
