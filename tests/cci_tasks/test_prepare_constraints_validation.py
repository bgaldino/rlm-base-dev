#!/usr/bin/env python3
"""
Invariant: prepare_constraints validates every model it imports.

    python tests/cci_tasks/test_prepare_constraints_validation.py

Needs PyYAML; no org and no CumulusCI install required.

Why this file exists
--------------------
Validation must cover every model import before the first of its data set runs. The
lifecycle must cycle each version it imports and must not reference retired models. The
manufacturing models have their own steps after qb's, and with the mfg flag off the flow
is qb's alone.
"""
import csv
import os
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent.parent


# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("prepare constraints validation")
check = harness.check


config = yaml.safe_load((REPO / "cumulusci.yml").read_text(encoding="utf-8"))
steps = config["flows"]["prepare_constraints"]["steps"]
ordered = sorted(steps.items(), key=lambda kv: float(kv[0]))

QB = "project_config.project__custom__constraints_data and project_config.project__custom__qb"
MFG = "project_config.project__custom__constraints_data and project_config.project__custom__mfg"
ROOT = "datasets/constraints"


def split(raw):
    return [v.strip() for v in (raw or "").split(",") if v.strip()]


def check_group(label, when, models):
    """One data set's steps: validate, import each model, deactivate, activate. Returns their numbers."""
    group = [(num, s) for num, s in ordered if s.get("when") == when]
    print(f"{label}: validate, import, deactivate, activate")
    tasks = [s["task"] for _, s in group]
    check(f"{label}: the steps are in that order",
          tasks == ["validate_cml"] + ["import_cml"] * len(models) + ["manage_expression_sets"] * 2, repr(tasks))
    options = [s.get("options") or {} for _, s in group]
    imported = [o["data_dir"] for o in options if "data_dir" in o]
    check(f"{label}: exactly the shipped models are imported", sorted(imported) == sorted(models), repr(imported))
    validated = [d for o in options for d in split(o.get("data_dirs"))]
    check(f"{label}: every imported model is validated, and no other", sorted(validated) == sorted(imported),
          repr(validated))
    cycles = [o for o in options if "operation" in o]
    check(f"{label}: one deactivate, then one activate",
          [o["operation"] for o in cycles] == ["deactivate_versions", "activate_versions"], repr(cycles))
    for o in cycles:
        versions = split(o["version_full_names"])
        check(f"{label}: {o['operation']} names every imported version, and no other",
              sorted(versions) == sorted(models.values()), repr(versions))
    return [num for num, _ in group]


def shipped(shape):
    """{model directory: version name} as the datasets on disk declare them."""
    found = {}
    for path in sorted((REPO / ROOT / shape).glob("*/ExpressionSetDefinitionVersion.csv")):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            found[f"{ROOT}/{shape}/{path.parent.name}"] = next(csv.DictReader(handle))["DeveloperName"]
    return found


def folders(shape):
    return {p.name for p in (REPO / ROOT / shape).iterdir() if p.is_dir()}


qb_models, mfg_models = shipped("qb"), shipped("mfg")
check("no other model folder is shipped for qb", folders("qb") == {"Server2", "QuantumBitBundle"}, repr(folders("qb")))
check("no other model folder is shipped for mfg", folders("mfg") == {"genSet", "fuelCell"}, repr(folders("mfg")))
check("only the two retained qb models are shipped",
      set(qb_models.values()) == {"Server2_V1", "QuantumBitBundle_V1"}, repr(qb_models))
check("the two manufacturing models are shipped",
      set(mfg_models.values()) == {"RLM_MFG_GeneratorSet_V1", "RLM_MFG_Fuel_Cell_V1"}, repr(mfg_models))

# One folder, one model name. When the set's ApiName and the version's DeveloperName disagree, import_cml
# writes the one and then can't find the other. The import doesn't read the other columns.
NAME_COLUMNS = {"ExpressionSet.csv": "ApiName", "ExpressionSetConstraintObj.csv": "ExpressionSet.ApiName",
                "ExpressionSetDefinitionContextDefinition.csv": "ExpressionSetApiName",
                "ExpressionSetDefinitionVersion.csv": "ExpressionSetDefinition.DeveloperName"}
for folder, version in {**qb_models, **mfg_models}.items():
    names = {}
    for name, column in NAME_COLUMNS.items():
        with (REPO / folder / name).open(encoding="utf-8-sig", newline="") as handle:
            names[name] = {row[column] for row in csv.DictReader(handle)}
    check(f"{folder}: every file names the model of {version}",
          all(found == {version.removesuffix("_V1")} for found in names.values()), repr(names))

qb_steps = check_group("qb", QB, qb_models)
mfg_steps = check_group("mfg", MFG, mfg_models)
check("the qb steps keep their numbers", qb_steps == [6, 7, 8, 9, 10], repr(qb_steps))
check("the manufacturing steps come last", mfg_steps == [n for n, _ in ordered][-len(mfg_steps):], repr(mfg_steps))
model_tasks = {"validate_cml", "import_cml", "manage_expression_sets"}
check("no model step has another condition",
      [n for n, s in ordered if s.get("task") in model_tasks] == qb_steps + mfg_steps)
dry = [n for n, s in ordered if "dry_run" in (s.get("options") or {})]
check("no step is a dry run, which would write no model and still pass", dry == [], repr(dry))
dry = [t for t in model_tasks if "dry_run" in (config["tasks"][t].get("options") or {})]
check("no task these steps run is a dry run by default", dry == [], repr(dry))
named = [n for n, s in ordered if "mfg" in str(s.get("when")) or "mfg" in str(s.get("options"))]
check("with mfg off, no step names manufacturing data", named == mfg_steps, repr(named))

print("the models' products and components load before the import, and the core comes after")
top = {s.get("flow"): float(n) for n, s in config["flows"]["prepare_rlm_org"]["steps"].items()}
check("prepare_product_data loads the manufacturing catalog",
      any(s.get("task") == "insert_mfg_pcm_data" for s in config["flows"]["prepare_product_data"]["steps"].values()))
check("prepare_product_data runs before prepare_constraints",
      top["prepare_product_data"] < top["prepare_constraints"])
check("prepare_manufacturing, whose access needs a constraints field, runs after it",
      top["prepare_constraints"] < top["prepare_manufacturing"])

sys.exit(harness.finish())
