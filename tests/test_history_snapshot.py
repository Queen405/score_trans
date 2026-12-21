from __future__ import annotations

from score_trans.exec.history.actions import HistoryActions
from score_trans.models.history.entities import HistoryPage
from score_trans.models.history.schemas import (
    BatchCreateRequest,
    BatchJianpuTextUpdate,
    PageCreate,
)
from score_trans.services.history.history_service import HistoryService


def _make_service(tmp_path) -> HistoryService:
    return HistoryService(tmp_path / "history.db")


def _make_batch(service: HistoryService, jianpu_text: str = "") -> int:
    batch = service.create_batch(
        [HistoryPage(input_file_name="a.png")],
        jianpu_text=jianpu_text,
    )
    return batch.id


def test_save_text_snapshot_keeps_only_newest_three(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)

    for text in ("1=C\n1", "1=C\n2", "1=C\n3", "1=C\n4"):
        service.update_batch_jianpu_text(batch_id, text)

    snapshots = service.list_snapshots(batch_id)
    assert [s.jianpu_text for s in snapshots] == ["1=C\n4", "1=C\n3", "1=C\n2"]


def test_save_text_snapshot_deduplicates_same_text(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)

    service.update_batch_jianpu_text(batch_id, "1=C\n1")
    service.update_batch_jianpu_text(batch_id, "1=C\n1")
    service.update_batch_jianpu_text(batch_id, "1=C\n1")

    snapshots = service.list_snapshots(batch_id)
    assert len(snapshots) == 1
    assert snapshots[0].jianpu_text == "1=C\n1"


def test_save_text_snapshot_records_empty_text(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)

    service.update_batch_jianpu_text(batch_id, "")

    snapshots = service.list_snapshots(batch_id)
    assert len(snapshots) == 1
    assert snapshots[0].jianpu_text == ""


def test_save_text_snapshot_persists_source(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)

    service.update_batch_jianpu_text(batch_id, "1=C\n1", source="save")
    service.update_batch_jianpu_text(batch_id, "1=C\n2", source="reset")

    snapshots = service.list_snapshots(batch_id)
    assert snapshots[0].source == "reset"
    assert snapshots[1].source == "save"


def test_save_text_snapshot_ignores_missing_batch(tmp_path) -> None:
    service = _make_service(tmp_path)

    service.update_batch_jianpu_text(9999, "1=C\n1")

    assert service.list_snapshots(9999) == []


def test_delete_batch_cascades_snapshots(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)
    service.update_batch_jianpu_text(batch_id, "1=C\n1")

    service.delete_batch(batch_id)

    assert service.list_snapshots(batch_id) == []


def test_list_snapshots_orders_by_id_desc(tmp_path) -> None:
    service = _make_service(tmp_path)
    batch_id = _make_batch(service)

    service.update_batch_jianpu_text(batch_id, "1=C\n1")
    service.update_batch_jianpu_text(batch_id, "1=C\n2")
    service.update_batch_jianpu_text(batch_id, "1=C\n3")

    snapshots = service.list_snapshots(batch_id)
    assert [s.id for s in snapshots] == sorted([s.id for s in snapshots], reverse=True)
    assert [s.jianpu_text for s in snapshots] == ["1=C\n3", "1=C\n2", "1=C\n1"]


def test_update_batch_jianpu_text_action_pushes_snapshot(tmp_path) -> None:
    actions = HistoryActions(HistoryService(tmp_path / "history.db"))
    created = actions.create_batch(
        BatchCreateRequest(pages=[PageCreate(input_file_name="a.png")])
    )
    batch_id = created.id

    actions.update_batch_jianpu_text(
        batch_id, BatchJianpuTextUpdate(jianpu_text="1=C\n1")
    )
    actions.update_batch_jianpu_text(
        batch_id,
        BatchJianpuTextUpdate(jianpu_text="1=C\n2", source="reset"),
    )

    snapshots = actions.list_jianpu_snapshots(batch_id)
    assert [s.jianpu_text for s in snapshots] == ["1=C\n2", "1=C\n1"]
    assert snapshots[0].source == "reset"
    assert snapshots[1].source == "save"


def test_update_batch_jianpu_text_auto_source_skips_snapshot(tmp_path) -> None:
    actions = HistoryActions(HistoryService(tmp_path / "history.db"))
    created = actions.create_batch(
        BatchCreateRequest(pages=[PageCreate(input_file_name="a.png")])
    )
    batch_id = created.id

    updated = actions.update_batch_jianpu_text(
        batch_id, BatchJianpuTextUpdate(jianpu_text="1=C\n1", source="auto")
    )

    assert updated.jianpu_text == "1=C\n1"
    assert actions.list_jianpu_snapshots(batch_id) == []
