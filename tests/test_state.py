import ipaddress
from models import StateInfo, PendingLink
from generate_clos import mark_link_applied



def make_state() -> StateInfo:
    state = StateInfo()
    state.pending_links["SPINE-1:g0/1|LEAF-1:g0/1"] = PendingLink(
        subnet=ipaddress.ip_network("10.10.10.0/30"),
        devices=["SPINE-1", "LEAF-1"],
        applied=[],
    )
    return state


def test_one_side_applied_keeps_link_pending():
    state = make_state()

    mark_link_applied("SPINE-1", state)

    assert "SPINE-1:g0/1|LEAF-1:g0/1" in state.pending_links
    assert state.pending_links["SPINE-1:g0/1|LEAF-1:g0/1"].applied == ["SPINE-1"]
    assert state.links == {}





def test_both_sides_applied_moves_link_to_committed():
    state = make_state()

    mark_link_applied("SPINE-1", state)
    mark_link_applied("LEAF-1", state)

    assert state.pending_links == {}
    assert str(state.links["SPINE-1:g0/1|LEAF-1:g0/1"]) == "10.10.10.0/30"



def test_unrelated_device_changes_nothing():
    state = make_state()

    mark_link_applied("LEAF-99", state)

    assert state.pending_links["SPINE-1:g0/1|LEAF-1:g0/1"].applied == []