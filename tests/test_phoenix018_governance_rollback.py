import json
import pytest
from src.rollback import save_snapshot, restore_snapshot
from src.state_manager import default_state

def test_rollback_round_trip_preserves_transactions_and_forces_dry_run(tmp_path):
    path=tmp_path/"rollback.json"; state=default_state(50); trades=[{"event_id":"e1","action":"BUY","fee_usd":.01}]
    digest=save_snapshot(path,state,trades); restored, restored_trades=restore_snapshot(path)
    assert restored == state and restored_trades == trades and len(digest)==64

def test_falsified_checkpoint_is_refused(tmp_path):
    path=tmp_path/"rollback.json"; save_snapshot(path,default_state(50),[])
    payload=json.loads(path.read_text()); payload["state"]["usdt_free_usd"]=-1; path.write_text(json.dumps(payload))
    with pytest.raises(RuntimeError,match="Empreinte"): restore_snapshot(path)

def test_rollback_rejects_live_snapshot(tmp_path):
    path=tmp_path/"rollback.json"; save_snapshot(path,default_state(50),[])
    payload=json.loads(path.read_text()); payload["mode"]="LIVE"; path.write_text(json.dumps(payload))
    with pytest.raises(RuntimeError): restore_snapshot(path)
