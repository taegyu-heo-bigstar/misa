import ipaddress
import socket

from fastapi.testclient import TestClient
from misa import discovery as d
from misa.gui import server

LOCAL = ipaddress.IPv4Interface("172.21.0.3/24")
SOURCE = ("172.21.0.2", 45871)
ITEM = dict(role="ringo", id="ringo-01", name="현관", version="0.0.1", contract="1", status="running")
OFFER = dict(ITEM, protocol="watari.discovery/1", kind="offer", nonce="a" * 32)


def test_offer_is_scoped():
    def read(addr=SOURCE, **fields):
        return d._offer(d._encode({**OFFER, **fields}), addr, LOCAL, "a" * 32, "ringo")

    assert read()["address"] == SOURCE[0]
    assert read(contract="2")["compatible"] is False
    for addr in (("172.21.0.3", 45871), ("172.22.0.4", 45871), ("172.21.0.2", 88)):
        assert read(addr) is None
    for fields in ({"nonce": "b" * 32}, {"role": "eyes"}, {"id": "bad@localhost"},
                   {"uri": "rtsp://example.invalid"}, {"version": []}, {"name": "bad\nlabel"}):
        assert read(**fields) is None


def test_gui_does_not_connect_and_rejects_alias_conflicts(tmp_path, monkeypatch):
    row = dict(ITEM, address=SOURCE[0], compatible=True, conflict=False)
    monkeypatch.setattr(server, "discover", lambda role: {"state": "ok", "items": [row.copy()]})
    monkeypatch.setattr(server, "inspect", lambda _: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.delenv("WATARI_DISCOVERY", raising=False)
    ips = [SOURCE[0]]
    monkeypatch.setattr(socket, "gethostbyname_ex", lambda alias: (alias, [], ips))
    with TestClient(server.create_app(tmp_path), base_url="http://localhost") as c:
        assert c.post("/api/discovery").status_code == 403
        def scan():
            return c.post("/api/discovery", headers={"X-Misa": "1"}).json()["items"][0]
        assert scan()["uri"] == "rtsp://ringo-01:8554/live/camera-1"
        ips.append("172.21.0.5")
        assert scan()["uri"] is None
        ips.pop()
        row.update(conflict=True, compatible=False)
        assert scan()["uri"] is None
