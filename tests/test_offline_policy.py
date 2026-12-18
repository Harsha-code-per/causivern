"""Ensure the default test harness blocks accidental network access."""

import socket

import pytest
from pytest_socket import SocketBlockedError


def test_external_socket_creation_is_blocked() -> None:
    with pytest.raises(SocketBlockedError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)
