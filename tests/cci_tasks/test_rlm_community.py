#!/usr/bin/env python3
"""
Offline checks for tasks/rlm_community.py and the site deploys wired to it.

    python tests/cci_tasks/test_rlm_community.py

No org required. The module degrades when CumulusCI is not installed.

Why this exists: the PRM, Billing Portal and Payments site deploys need a value from the
target org (a Network's sender address, the running user's username) where the repo holds
a placeholder. They used to write that value into the tracked file, deploy, and restore
the placeholder in a later flow step; a failed deploy skipped the restore and left a real
address in the working tree. The value now goes into the deploy package only. These checks
pin that: the substitution happens in the zip, nothing in this module writes a file, and
no flow step patches or reverts a tracked file again.
"""
import io
import os
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO_ROOT))

import yaml  # noqa: E402

from tasks import rlm_community as mod  # noqa: E402
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("rlm community")
check = harness.check

MODULE_SRC = (REPO_ROOT / "tasks" / "rlm_community.py").read_text(encoding="utf-8")
CCI = yaml.safe_load((REPO_ROOT / "cumulusci.yml").read_text(encoding="utf-8"))
PLACEHOLDER = "sender@example.com"
NETWORK = f"<Network><emailSenderAddress>{PLACEHOLDER}</emailSenderAddress><x>1</x></Network>"
SITES = {
    "deploy_post_prm": ("unpackaged/post_prm/force-app/main/default/networks/rlm.network-meta.xml", "rlm"),
    "deploy_post_billing_portal": (
        "unpackaged/post_billing_portal/force-app/main/default/networks/Billing Portal.network-meta.xml",
        "Billing Portal",
    ),
}
PAYMENTS_SITE = REPO_ROOT / "unpackaged/post_payments/sites/Payments_Webhook.site-meta.xml"
RETIRED = (
    "patch_network_email_for_deploy", "revert_network_email_after_deploy",
    "patch_payments_site_for_deploy", "revert_payments_site_after_deploy",
)


def raises(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - the module's stand-ins are RuntimeError/ValueError
        return str(e)
    return None


def package(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return zipfile.ZipFile(buf)


def context(records, sent=None):
    def query(soql):
        if sent is not None:
            sent.append(soql)
        return {"records": records}

    return SimpleNamespace(
        org_config=SimpleNamespace(salesforce_client=SimpleNamespace(query=query)),
        logger=SimpleNamespace(info=lambda *_: None),
    )


def transform(name="rlm"):
    return mod.NetworkSenderTransform(name, PLACEHOLDER)


def check_the_package_gets_the_orgs_address(_):
    sent = []
    files = {"networks/rlm.network": NETWORK, "package.xml": "<Package/>", "sites/a.site": NETWORK}
    out = transform().process(package(files), context([{"EmailSenderAddress": " real@org.test "}], sent))
    check("network_file_carries_the_org_address",
          out.read("networks/rlm.network").decode() == NETWORK.replace(PLACEHOLDER, "real@org.test"),
          out.read("networks/rlm.network").decode())
    check("other_files_are_untouched",
          out.read("sites/a.site").decode() == NETWORK and out.read("package.xml").decode() == "<Package/>")
    check("every_file_is_kept", sorted(out.namelist()) == sorted(files), repr(out.namelist()))
    check("one_query_for_the_named_network", len(sent) == 1 and "Name = 'rlm'" in sent[0], repr(sent))


def check_the_address_is_escaped_for_xml(_):
    out = transform().process(package({"networks/rlm.network": NETWORK}),
                              context([{"EmailSenderAddress": "a&b@org.test"}]))
    check("ampersand_is_escaped", b"<emailSenderAddress>a&amp;b@org.test</emailSenderAddress>"
          in out.read("networks/rlm.network"))


def check_the_network_name_is_quoted(_):
    sent = []
    raises(lambda: mod.network_sender_address(context([], sent).org_config, "a'b\nc"))
    check("a_quote_in_the_name_cannot_end_the_literal",
          len(sent) == 1 and "a'b" not in sent[0] and "\n" not in sent[0], repr(sent))


def check_a_package_without_the_placeholder_is_refused(_):
    asked = []
    cases = {
        "no_network_file": {"package.xml": "<Package/>"},
        "placeholder_already_replaced": {"networks/rlm.network": NETWORK.replace(PLACEHOLDER, "real@org.test")},
        "placeholder_twice_in_one_file": {"networks/rlm.network": NETWORK + NETWORK},
        "two_network_files": {"networks/a.network": NETWORK, "networks/b.network": NETWORK},
        "placeholder_outside_networks": {"sites/rlm.network": NETWORK},
    }
    for label, files in cases.items():
        error = raises(lambda: transform().process(package(files), context([{"EmailSenderAddress": "x@y.z"}], asked)))
        check(f"refused_{label}", error is not None and PLACEHOLDER in error, repr(error))
    check("the_org_is_not_read_for_a_package_that_is_refused", asked == [], repr(asked))


def check_a_missing_network_or_address_is_refused(_):
    files = {"networks/rlm.network": NETWORK}
    error = raises(lambda: transform("Billing Portal").process(package(files), context([])))
    check("missing_network_names_both_community_steps",
          error is not None and "Billing Portal" in error
          and "create_partner_central" in error and "create_billing_portal" in error, repr(error))
    for label, record in (("null", {"EmailSenderAddress": None}), ("blank", {"EmailSenderAddress": "  "}), ("absent", {})):
        error = raises(lambda: transform().process(package(files), context([record])))
        check(f"{label}_address_is_refused", error is not None and "no EmailSenderAddress" in error, repr(error))


def check_the_transform_list_is_copied(_):
    shared = ["existing"]
    options = {"network_name": "rlm", "placeholder_email": PLACEHOLDER}
    out = mod.with_sender(shared, options)
    check("shared_list_is_not_mutated", shared == ["existing"] and out is not shared, repr(shared))
    check("sender_transform_is_appended",
          out[:1] == ["existing"] and isinstance(out[-1], mod.NetworkSenderTransform)
          and (out[-1].network_name, out[-1].placeholder) == ("rlm", PLACEHOLDER))
    for missing in options:
        partial = {k: v for k, v in options.items() if k != missing}
        error = raises(lambda: mod.with_sender([], {**partial, missing: "  "}))
        check(f"{missing}_is_required", error is not None and missing in error, repr(error))


def check_the_fragment_variant_keeps_the_sender_transform(_):
    # DeployWithFragments copies self.transforms in _init_options and deploys with the copy,
    # so the class that adds the sender transform must come after it in the MRO.
    mro = mod.DeployNetworkMetadataWithFragments.__mro__
    check("fragments_class_runs_before_the_sender_class",
          mro.index(mod.DeployWithFragments) < mro.index(mod.DeployNetworkMetadata), repr(mro))
    options = mod.DeployNetworkMetadataWithFragments.task_options
    check("fragment_variant_declares_both_option_sets",
          all(name in options for name in ("fragments", "flag", "network_name", "placeholder_email")), repr(sorted(options)))


def check_the_module_writes_no_file(_):
    for needle in ('open(', "write_text", "os.path", "repo_root"):
        check(f"module_has_no_{needle.strip('(')}", needle not in MODULE_SRC,
              "tasks/rlm_community.py must change the deploy package, never a file on disk")


def check_the_site_deploys_are_wired(_):
    tasks = CCI["tasks"]
    for name, (meta_path, network) in SITES.items():
        task = tasks[name]
        options = task.get("options", {})
        text = (REPO_ROOT / meta_path).read_text(encoding="utf-8")
        check(f"{name}_uses_a_sender_substituting_class",
              task["class_path"].startswith("tasks.rlm_community.DeployNetworkMetadata"), task["class_path"])
        check(f"{name}_names_its_network", options.get("network_name") == network, repr(options.get("network_name")))
        placeholder = options.get("placeholder_email", "")
        check(f"{name}_placeholder_is_in_the_repo_file_once",
              placeholder.endswith("@example.com") and text.count(mod.sender_tag(placeholder)) == 1, placeholder)
        check(f"{name}_bundle_holds_the_file", meta_path.startswith(options.get("path", "\0") + "/"), repr(options.get("path")))
    patterns = [
        pattern
        for spec in tasks["deploy_post_payments_site"].get("options", {}).get("transforms", [])
        if spec.get("transform") == "find_replace"
        for pattern in spec.get("options", {}).get("patterns", [])
    ]
    site = PAYMENTS_SITE.read_text(encoding="utf-8")
    ok = len(patterns) == 1 and patterns[0].get("inject_username") is True and all(
        f"<{tag}>{patterns[0].get('find')}</{tag}>" in site for tag in ("siteAdmin", "siteGuestRecordDefaultOwner"))
    check("payments_site_injects_the_running_username_for_its_placeholder", ok, repr(patterns))


def check_no_step_patches_a_tracked_file(_):
    check("retired_tasks_are_not_defined", not [t for t in RETIRED if t in CCI["tasks"]])
    used = [
        f"{flow}:{number}"
        for flow, spec in CCI["flows"].items()
        for number, step in (spec.get("steps") or {}).items()
        if isinstance(step, dict) and step.get("task") in RETIRED
    ]
    check("no_flow_step_runs_a_retired_task", not used, repr(used))


def main():
    checks = (
        check_the_package_gets_the_orgs_address,
        check_the_address_is_escaped_for_xml,
        check_the_network_name_is_quoted,
        check_a_package_without_the_placeholder_is_refused,
        check_a_missing_network_or_address_is_refused,
        check_the_transform_list_is_copied,
        check_the_fragment_variant_keeps_the_sender_transform,
        check_the_module_writes_no_file,
        check_the_site_deploys_are_wired,
        check_no_step_patches_a_tracked_file,
    )
    for fn in checks:
        try:
            fn(None)
        except Exception as exc:  # a check that blows up is a failure, not a crash
            check(fn.__name__.replace("check_", ""), False, f"check raised {type(exc).__name__}: {exc}")

    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
