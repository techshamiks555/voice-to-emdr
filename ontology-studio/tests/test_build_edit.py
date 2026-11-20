import json

import pyoxigraph as ox
import pytest

from ontology_studio.build import PROV, PROVENANCE_GRAPH, V2E, build, default_inputs
from ontology_studio.changes import ChangeRequest, compile_update
from ontology_studio.gates import run_gates
from ontology_studio.impact import check_contracts, load_contracts
from ontology_studio.release import ids_pack
from ontology_studio.studio import Studio


def cr(cr_id, *ops, author="human:alice", author_type="human", **kw):
    return ChangeRequest.model_validate(
        {
            "cr_id": cr_id,
            "base_release": "0.1.0",
            "author_id": author,
            "author_type": author_type,
            "rationale": "test change request for the gates",
            "operations": list(ops),
            **kw,
        }
    )


def test_build_is_deterministic_and_every_graph_has_provenance(module_root):
    st = Studio(module_root)
    a = build(default_inputs(st.terminology_path, "urn:x"))
    b = build(default_inputs(st.terminology_path, "urn:x"))
    assert a.release_hash == b.release_hash
    graphs = {q.graph_name.value for q in a.store if q.graph_name.value != PROVENANCE_GRAPH}
    for g in graphs:
        derived = list(
            a.store.quads_for_pattern(
                ox.NamedNode(g),
                ox.NamedNode(PROV + "wasDerivedFrom"),
                None,
                ox.NamedNode(PROVENANCE_GRAPH),
            )
        )
        checksum = list(
            a.store.quads_for_pattern(
                ox.NamedNode(g),
                ox.NamedNode(V2E + "sourceChecksum"),
                None,
                ox.NamedNode(PROVENANCE_GRAPH),
            )
        )
        assert derived and checksum, g
    other = module_root / "data" / "raw" / "FDA-CDRH_NCIt_Terminology_Subsets.txt"
    other.write_text(
        other.read_text().replace("Synthetic Mechanical Jam", "Synthetic Mechanical Jam changed")
    )
    c = build(default_inputs(other, "urn:x"))
    assert c.release_hash != a.release_hash


def test_source_build_passes_gates(module_root):
    st = Studio(module_root)
    assert run_gates(st.source_build().store).passed


SEEDED_INVALID = {
    "cycle": [{"op": "move", "code": "A14", "broader": ["A140801"]}],
    "dangling mapping": [
        {"op": "add_mapping", "code": "A1405", "target": "A999999", "relation": "closeMatch"}
    ],
    "duplicate preferred label": [
        {"op": "add_concept", "code": "A0506", "pref_label": "Second label", "definition": "dup"}
    ],
    "delete a concept a contract uses": [{"op": "delete_concept", "code": "A140801"}],
    "deprecate a used concept without replacement": [{"op": "deprecate", "code": "A090807"}],
    "missing definition on a new concept": [
        {"op": "add_concept", "code": "A0599", "pref_label": "x", "definition": ""}
    ],
    "replacement does not exist": [{"op": "deprecate", "code": "A0506", "replaced_by": "A0598"}],
}


@pytest.mark.parametrize("name", list(SEEDED_INVALID))
def test_seeded_invalid_change_requests_are_rejected(module_root, name):
    st = Studio(module_root)
    st.init()
    v = st.validate(cr("cr-bad", *SEEDED_INVALID[name]))
    assert not v.passed, name
    assert v.gates.failures


def test_valid_change_publishes_reproducible_release_and_rolls_back(module_root):
    st = Studio(module_root)
    assert st.init() == "0.1.0"
    v = st.validate(
        cr(
            "cr-0001",
            {"op": "set_label", "code": "A0506", "label": "Synthetic stuck part", "kind": "alt"},
        )
    )
    assert v.passed and v.next_version == "0.2.0" and not v.breaking
    assert st.publish(v) == "0.2.0"
    ok, rebuilt, expected = Studio(module_root).check("0.2.0")
    assert ok and rebuilt == expected
    notes = (module_root / "releases" / "0.2.0" / "NOTES.md").read_text()
    assert "A0506" in notes and "Synthetic" not in notes  # codes only, no labels
    pack = json.loads((module_root / "releases" / "0.2.0" / "pack-ids.json").read_text())
    assert "label" not in pack["concepts"]["A0506"]
    st.releases.rollback("0.1.0")
    idx = st.releases.index()
    assert idx["current"] == "0.1.0" and idx["history"][-1]["event"] == "rollback"
    with pytest.raises(ValueError, match="immutable"):
        st.releases.publish(
            v.candidate, "0.2.0", "x", parent="0.1.0", change_requests=[], notes="", inputs={}
        )


def test_breaking_change_is_major_and_contracts_catch_it(module_root):
    st = Studio(module_root)
    st.init()
    v = st.validate(cr("cr-0002", {"op": "deprecate", "code": "A090807", "replaced_by": "A0908"}))
    assert v.passed and v.breaking and v.next_version == "1.0.0"
    assert v.summary()["required_approvals"] == 2
    expectations = load_contracts(module_root / "contracts")
    failures = check_contracts(ids_pack(v.candidate, "x"), expectations)
    assert set(failures) == {"synthetic-scenarios:A090807"}
    assert "synthetic-scenarios:A090807" in v.impact.contracts


def test_move_impact_includes_descendants_and_contract_parents(module_root):
    st = Studio(module_root)
    st.init()
    v = st.validate(cr("cr-0003", {"op": "move", "code": "A1405", "broader": ["A05"]}))
    assert "A140505" in v.impact.codes
    assert "synthetic-scenarios:A140505" in v.impact.contracts
    assert "shape-NoBroaderCycle" in v.impact.shapes


def test_sparql_update_escapes_literals():
    c = cr(
        "cr-esc", {"op": "set_label", "code": "A05", "label": 'say "hi" \\ there', "kind": "alt"}
    )
    text = compile_update(c)
    assert '\\"hi\\"' in text and "\\\\ there" in text
