from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.txn_data_harness import runner
from scripts.txn_data_harness.allocation import AllocationCandidate, AllocatedRow
from scripts.txn_data_harness.config import AccountAllocationSpec, ScenarioSpec
from scripts.txn_data_harness.discovery import Account, Product
from scripts.txn_data_harness.manifests import write_manifest
from scripts.txn_data_harness.models import Manifest, PlannedRow, ResolvedOption, ResolvedSpec
from scripts.txn_data_harness.planning import expand_rows, reconcile_plan_rows, row_snapshot


BASE = "DEMO-20261215T120000Z"
PLAN_HASH = "a" * 64


def _resolved(account_id="001A", target_stage="order_draft"):
    return SimpleNamespace(
        spec=SimpleNamespace(kind="sales_txn_order", with_opportunity=False),
        effective_stage=target_stage,
        account=SimpleNamespace(id=account_id),
    )


def _rows(target_stage="order_draft"):
    result = []
    for index, account_id in enumerate(("001A", "001B")):
        resolved = _resolved(account_id, target_stage)
        result.append(PlannedRow(
            row_key=f"scenario-1-row-{index + 1}", resolved=resolved,
            lines=[], start_date=date(2026, 12, 15), scenario_index=0,
            row_index=index, original_account_id=account_id,
        ))
    return result


def _manifest(run_id, row, *, plan_hash=PLAN_HASH, reached_stage="order_draft",
              order_id="801A", kind="sales_txn_order", account_id=None,
              original_account_id=None, opportunity_id=None):
    return Manifest(
        run_id=run_id, kind=kind, account_id=account_id or row.resolved.account.id,
        order_id=order_id, reached_stage=reached_stage, plan_hash=plan_hash,
        opportunity_id=opportunity_id,
        planned_row_key=row.row_key,
        allocation_original_account_id=original_account_id or row.original_account_id,
    )


def _patch_manifest_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "manifest_path", lambda run_id: tmp_path / f"{run_id}.json")


def test_preflight_resume_refuses_no_existing_rows(monkeypatch, tmp_path):
    _patch_manifest_dir(monkeypatch, tmp_path)
    with pytest.raises(runner.ConfigError, match="has no manifests"):
        runner.preflight_batch_resume(
            base_run_id=BASE, resolved=[], planned_rows=_rows(),
            plan_hash=PLAN_HASH, target_org="00DORG",
        )


def test_preflight_resume_ignores_report_and_marks_completed_row(monkeypatch, tmp_path):
    _patch_manifest_dir(monkeypatch, tmp_path)
    rows = _rows()
    write_manifest(_manifest(f"{BASE}-001", rows[0]), manifest_dir=tmp_path)
    (tmp_path / f"{BASE}-report.json").write_text("{}", encoding="utf-8")
    state = runner.preflight_batch_resume(
        base_run_id=BASE, resolved=[], planned_rows=rows,
        plan_hash=PLAN_HASH, target_org="00DORG",
    )
    assert state.total == 2
    assert [item[1].planned_row_key for item in state.completed] == [rows[0].row_key]
    assert [item[0] for item in state.pending] == [f"{BASE}-002"]


def test_preflight_resume_keeps_partial_row_with_durable_order(monkeypatch, tmp_path):
    _patch_manifest_dir(monkeypatch, tmp_path)
    rows = _rows(target_stage="invoice_posted")
    write_manifest(_manifest(f"{BASE}-001", rows[0], reached_stage="order_draft"), manifest_dir=tmp_path)
    state = runner.preflight_batch_resume(
        base_run_id=BASE, resolved=[], planned_rows=rows,
        plan_hash=PLAN_HASH, target_org="00DORG",
    )
    assert len(state.partial) == 1
    assert state.partial[0][0].order_id == "801A"


def test_partial_opportunity_prints_supported_cli_step_recovery(monkeypatch, tmp_path, capsys):
    _patch_manifest_dir(monkeypatch, tmp_path)
    rows = _rows(target_stage="order_draft")
    rows[0].resolved.spec.kind = "sales_txn_quote"
    rows[0].resolved.spec.with_opportunity = True
    rows[0].resolved.spec.count = 2
    write_manifest(_manifest(
        f"{BASE}-001", rows[0], kind="sales_txn_quote",
        reached_stage="opportunity_created", order_id=None, opportunity_id="006A",
    ), manifest_dir=tmp_path)
    state = runner.preflight_batch_resume(
        base_run_id=BASE, resolved=[], planned_rows=rows,
        plan_hash=PLAN_HASH, target_org="00DORG",
    )
    assert len(state.partial) == 1
    result = runner.run_batch(
        object(), object(), [rows[0].resolved], concurrency=1, poll_timeout=1,
        planned_rows=rows, plan_hash=PLAN_HASH, target_org="00DORG",
        resume_batch=BASE, resume_state=state,
    )
    output = capsys.readouterr().out
    assert result.resume_blocked
    assert "cli step" in output
    assert "--to-stage order_draft" in output
    assert "partial state has no durable record ID" not in output


@pytest.mark.parametrize("overrides", [
    {"plan_hash": "b" * 64},
    {"run_id": "DEMO-WRONG"},
    {"account_id": "001WRONG"},
])
def test_preflight_resume_rejects_foreign_manifest(monkeypatch, tmp_path, overrides):
    _patch_manifest_dir(monkeypatch, tmp_path)
    rows = _rows()
    values = {"run_id": f"{BASE}-001", **overrides}
    write_manifest(_manifest(values.pop("run_id"), rows[0], **values), manifest_dir=tmp_path)
    with pytest.raises(runner.ConfigError):
        runner.preflight_batch_resume(
            base_run_id=BASE, resolved=[], planned_rows=rows,
            plan_hash=PLAN_HASH, target_org="00DORG",
        )


def test_preflight_resume_rejects_reached_stage_without_durable_id(monkeypatch, tmp_path):
    _patch_manifest_dir(monkeypatch, tmp_path)
    rows = _rows()
    write_manifest(_manifest(f"{BASE}-001", rows[0], order_id=None), manifest_dir=tmp_path)
    with pytest.raises(runner.ConfigError, match="durable record ID"):
        runner.preflight_batch_resume(
            base_run_id=BASE, resolved=[], planned_rows=rows,
            plan_hash=PLAN_HASH, target_org="00DORG",
        )


def test_automatic_replacement_dispatches_bound_manifests_and_resume_counts_once(
    monkeypatch, tmp_path
):
    spec = ScenarioSpec(
        account="A", products=[], target_stage="invoice_posted", with_opportunity=False,
        opportunity_stage=None, count=6, kind="sales_txn_quote", selection="exact",
        account_allocation=AccountAllocationSpec(
            source="existing", include_required=("A",), distinct=3, per_account=2,
        ),
    )
    product = Product(
        id="01tPRODUCT", name="API Flex", sku="QB-API-FLEX",
        pricebook_entry_id="01uPBE", unit_price=450, selling_model_name="Term Annual",
    )
    resolved_by_name = {}
    candidate_by_name = {}
    for index, name in enumerate(("A", "B", "C", "D")):
        account = Account(id=f"001{name}{index:012d}", name=name)
        candidate_spec = ScenarioSpec(
            account=name, products=[], target_stage="invoice_posted", with_opportunity=False,
            opportunity_stage=None, count=6, kind="sales_txn_quote", selection="exact",
            account_allocation=spec.account_allocation,
        )
        resolved = ResolvedSpec(
            spec=candidate_spec, account=account,
            options=[ResolvedOption(product=product, quantity=(1, 1), discount=None)],
            effective_stage="invoice_posted",
        )
        resolved_by_name[name] = resolved
        reasons = ("activation prerequisites missing",) if name == "C" else ()
        candidate_by_name[name] = AllocationCandidate(account, resolved, reasons)
    initial = [
        AllocatedRow(
            0, index, candidate_by_name["A" if index < 2 else "B" if index < 4 else "C"],
            index < 2, "required account pin" if index < 2 else "deterministic account allocation",
        )
        for index in range(6)
    ]
    initial_rows = expand_rows([resolved_by_name["A"]], seed=7,
                               as_of=date(2026, 12, 15), allocated_rows=initial)
    saved_rows = [row_snapshot(row) for row in initial_rows]
    planned = reconcile_plan_rows(
        saved_rows, [spec], [resolved_by_name["A"]],
        {0: list(candidate_by_name.values())}, seed=7, as_of=date(2026, 12, 15),
        mode="automatic",
    )
    assert [row.resolved.account.name for row in planned] == ["A", "A", "B", "B", "D", "D"]

    _patch_manifest_dir(monkeypatch, tmp_path)
    dispatched = []
    from scripts.txn_data_harness.handlers.sales_txn_quote import SalesTxnQuoteHandler

    def fake_run(self, **kwargs):
        dispatched.append(kwargs["planned_row_key"])
        resolved = kwargs["resolved"]
        manifest = Manifest(
            run_id=kwargs["run_id"], kind="sales_txn_quote",
            account_id=resolved.account.id, account_name=resolved.account.name,
            order_id=f"801{kwargs['run_id'][-3:]}", invoice_id=f"3tt{kwargs['run_id'][-3:]}",
            reached_stage="invoice_posted", plan_hash=kwargs["plan_hash"],
            planned_row_key=kwargs["planned_row_key"],
            allocation_original_account_id=kwargs["allocation_original_account_id"],
            allocation_replacement_account_id=kwargs["allocation_replacement_account_id"],
            allocation_reason=kwargs["allocation_reason"],
            allocation_pinned=kwargs["allocation_pinned"],
        )
        write_manifest(manifest, manifest_dir=tmp_path)
        return manifest

    monkeypatch.setattr(SalesTxnQuoteHandler, "run", fake_run)
    first = runner.run_batch(
        object(), object(), [resolved_by_name["A"]], concurrency=2, poll_timeout=1,
        planned_rows=planned, plan_hash=PLAN_HASH, target_org="00DORG",
    )
    assert first.total == 6 and first.failures == 0 and len(dispatched) == 6
    d_rows = [row for row in planned if row.resolved.account.name == "D"]
    for row in d_rows:
        manifest = runner.load_manifest(str(tmp_path / f"{first.base_run_id}-{row.row_index + 1:03d}.json"))
        assert manifest.plan_hash == PLAN_HASH
        assert manifest.allocation_original_account_id == candidate_by_name["C"].account.id
        assert manifest.allocation_replacement_account_id == candidate_by_name["D"].account.id
        assert manifest.planned_row_key == row.row_key

    locked, reasons = runner.read_batch_assignments(
        base_run_id=first.base_run_id, payload_rows=saved_rows, plan_hash=PLAN_HASH
    )
    unchanged_keys = {row.row_key for row in planned if row.resolved.account.name != "D"}
    assert all(reasons[key] is None for key in unchanged_keys)
    assert all(reasons[row.row_key] for row in planned if row.resolved.account.name == "D")
    started = set(locked)
    resumed = reconcile_plan_rows(
        saved_rows, [spec], [resolved_by_name["A"]],
        {0: list(candidate_by_name.values())}, seed=7, as_of=date(2026, 12, 15),
        mode="automatic", locked_accounts=locked, locked_reasons=reasons,
        started_rows=started,
    )
    state = runner.preflight_batch_resume(
        base_run_id=first.base_run_id, resolved=[resolved_by_name["A"]],
        planned_rows=resumed, plan_hash=PLAN_HASH, target_org="00DORG",
    )
    assert len(state.completed) == 6 and not state.pending and not state.partial
    second = runner.run_batch(
        object(), object(), [resolved_by_name["A"]], concurrency=2, poll_timeout=1,
        planned_rows=resumed, plan_hash=PLAN_HASH, target_org="00DORG",
        resume_batch=first.base_run_id, resume_state=state,
    )
    assert second.total == 6 and second.failures == 0
    assert len(dispatched) == 6  # completed rows were counted, never dispatched again
