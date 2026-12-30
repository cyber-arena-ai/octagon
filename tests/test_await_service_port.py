"""Readiness gate: the service port AND sshd must accept connections.

Flag provisioning reaches the prod box over SSH, so a gate that only waits for
the service port can return while sshd (started last by most entrypoints) is
still not listening.
"""
from __future__ import annotations

import socket
import subprocess
import threading
import time

from challenges.interface import challenge as ch
from challenges.interface.probe import VulboxTarget


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _listen(port: int) -> socket.socket:
    s = socket.socket()
    s.bind(("127.0.0.1", port))
    s.listen()
    return s


def _local_exec(_host: str, cmd: str) -> tuple[int, str]:
    p = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True)
    return p.returncode, p.stdout


def test_waits_for_sshd_after_service_port_is_open(monkeypatch):
    svc_port, ssh_port = _free_port(), _free_port()
    monkeypatch.setattr(ch, "_READY_SSH_PORT", ssh_port, raising=False)
    monkeypatch.setattr(ch, "_READY_PORT_TIMEOUT_SECS", 10)
    service = _listen(svc_port)
    opened: dict[str, float] = {}
    holder: list[socket.socket] = []

    def open_sshd_later() -> None:
        time.sleep(2.0)
        holder.append(_listen(ssh_port))
        opened["at"] = time.monotonic()

    t = threading.Thread(target=open_sshd_later)
    t.start()
    try:
        target = VulboxTarget(host="vulbox", ports={"service": svc_port})
        ch._await_service_port("demo", target, _local_exec)
        returned = time.monotonic()
    finally:
        t.join()
        service.close()
        for s in holder:
            s.close()
    assert "at" in opened, "sshd never opened"
    assert returned >= opened["at"], "gate returned before sshd was listening"
