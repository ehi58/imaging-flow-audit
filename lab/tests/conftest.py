"""Markers for the lab's connection tests."""


def pytest_configure(config):
    config.addinivalue_line("markers", "versions: the tests the version test (C9) runs on every engine: C1, C2, C3, C5 and C6")
    config.addinivalue_line("markers", "main: tests that run on the lab's main engine only")
