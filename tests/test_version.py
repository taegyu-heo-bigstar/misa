import json
import subprocess
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from misa import __version__
from misa.version import metadata
from misa.eyes import create_app

class Provider:
    def initialize(self): pass
    def shutdown(self): pass

def test_cli_versions():
    assert subprocess.check_output([sys.executable,"-m","misa.cli","--version"],text=True).strip()==__version__
    info=json.loads(subprocess.check_output([sys.executable,"-m","misa.cli","version","--json"],text=True))
    assert info==metadata("misa-cli")

def test_eyes_version():
    with TestClient(create_app(Provider(),"test","t"*32)) as c:
        assert c.get("/version").status_code==403
        v=c.get("/version",headers={"Authorization":"Bearer "+"t"*32})
        assert v.status_code==200
        assert v.json()==metadata("shinigami-eyes")
        assert v.json()["contracts"]=={"misa.eyes-http":"1"}
        assert c.get("/health").json()=={"status":"ok"}

def test_metadata_source_of_truth():
    root=Path(__file__).resolve().parents[1]
    import tomllib
    assert (root/"VERSION").read_text().strip()==__version__==tomllib.loads((root/"pyproject.toml").read_text())["project"]["version"]

def test_remote_contract_uses_schema_and_role_declaration():
    from misa.shared_inference import eyes_contract_state
    eyes = metadata("shinigami-eyes")
    assert eyes_contract_state(eyes) == "DECLARED_MATCH"
    assert eyes_contract_state({**eyes, "contracts":{"misa.eyes-http":"2"}}) == "DECLARED_MISMATCH"
    for invalid in [None, {}, metadata("misa-cli"), {**eyes, "schema_version":2},
                    {**eyes, "schema_version":True}, {**eyes, "contracts":None},
                    {**eyes, "contracts":{"misa.eyes-http":1}}]:
        assert eyes_contract_state(invalid) == "UNKNOWN"

def test_eyes_health_redacts_and_bounds():
    from misa.eyes_health import collect
    endpoints={"/health":{"status":"ok"},"/models":{"model":"model.pt"},"/metrics":{"queue_depth":2,"queue_capacity":16}}
    assert collect(endpoints.__getitem__)["queue_depth"]==2
    endpoints["/models"]["model"]="/private/secret/model.pt"
    import pytest
    with pytest.raises(ValueError):
        collect(endpoints.__getitem__)
