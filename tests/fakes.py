# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 Alex Lane (modem7)
import requests


class FakeResponse:
    def __init__(self, body=None, status=200, headers=None):
        self.body, self.status_code, self.headers = body, status, headers or {}

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


class FakeSession:
    def __init__(self, routes):
        self.routes, self.headers, self.verify, self.calls = routes, {}, True, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        for suffix, value in self.routes.items():
            if url.endswith(suffix):
                if callable(value):
                    value = value(params or {})
                return value if isinstance(value, FakeResponse) else FakeResponse(value)
        return FakeResponse(status=404)
