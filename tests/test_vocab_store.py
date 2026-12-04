import json

import pytest

from src.state.vocab_store import (
    AUTO_MASTER_THRESHOLD,
    LABEL_IGNORED,
    LABEL_MASTERED,
    LABEL_USEFUL,
    MAX_CONTEXTS,
    VocabStore,
)


@pytest.fixture
def store(tmp_path):
    return VocabStore(tmp_path / "user_state" / "en_vocab.json")


def test_unknown_lemma_is_new(store):
    assert store.get_status("anything") == "NEW"
    assert store.get_encounters("anything") == 0
    assert not store.is_excluded("anything")


def test_useful_moves_to_learning(store):
    entry = store.apply_label("hinge on", LABEL_USEFUL)
    assert entry["status"] == "LEARNING"
    assert entry["positive_reviews"] == 1


def test_auto_promotion_to_mastered(store):
    for _ in range(AUTO_MASTER_THRESHOLD - 1):
        store.apply_label("hinge on", LABEL_USEFUL)
    assert store.get_status("hinge on") == "LEARNING"
    store.apply_label("hinge on", LABEL_USEFUL)
    assert store.get_status("hinge on") == "MASTERED"
    assert store.is_excluded("hinge on")


def test_mastered_label(store):
    store.apply_label("x", LABEL_MASTERED)
    assert store.get_status("x") == "MASTERED"


def test_ignored_label(store):
    store.apply_label("x", LABEL_IGNORED)
    assert store.get_status("x") == "IGNORED"
    assert store.is_excluded("x")


def test_invalid_label_and_status(store):
    with pytest.raises(ValueError):
        store.apply_label("x", 5)
    with pytest.raises(ValueError):
        store.set_status("x", "FORGOTTEN")


def test_lemma_normalization(store):
    store.apply_label("  Hinge   ON ", LABEL_USEFUL)
    assert store.get_status("hinge on") == "LEARNING"


def test_record_encounter_and_context_cap(store):
    for i in range(MAX_CONTEXTS + 3):
        store.record_encounter("phase out", f"sentence {i}")
    entry = store.get("phase out")
    assert entry["encounters"] == MAX_CONTEXTS + 3
    assert len(entry["contexts"]) == MAX_CONTEXTS
    assert entry["contexts"][-1] == f"sentence {MAX_CONTEXTS + 2}"
    assert entry["last_seen"]
    # encounter alone does not change status
    assert entry["status"] == "NEW"


def test_duplicate_context_not_repeated(store):
    store.record_encounter("x", "same")
    store.record_encounter("x", "same")
    assert store.get("x")["contexts"] == ["same"]


def test_persistence_roundtrip(store):
    store.apply_label("hinge on", LABEL_USEFUL)
    store.apply_label("noise", LABEL_IGNORED)
    store.save()
    reloaded = VocabStore(store.path)
    assert reloaded.get_status("hinge on") == "LEARNING"
    assert reloaded.get_status("noise") == "IGNORED"
    data = json.loads(store.path.read_text())
    assert set(data["hinge on"]) == {"status", "encounters", "positive_reviews", "last_seen", "contexts"}


def test_save_leaves_no_temp_files(store):
    store.apply_label("x", LABEL_USEFUL)
    store.save()
    assert [p.name for p in store.path.parent.iterdir()] == ["en_vocab.json"]


def test_corrupt_status_rejected(tmp_path):
    path = tmp_path / "en_vocab.json"
    path.write_text(json.dumps({"x": {"status": "WEIRD"}}))
    with pytest.raises(ValueError):
        VocabStore(path)


def test_for_lang_path(tmp_path):
    assert VocabStore.for_lang(tmp_path, "ja").path == tmp_path / "user_state" / "ja_vocab.json"
