#!/usr/bin/env python3
"""scripts/setup_ui/ in a real browser, against a faked Salesforce org (no org, no network).

Not part of pr_gate.py, whose environment has no Playwright. Run it after changing scripts/setup_ui/:

    .venv-ui/bin/python tests/test_setup_ui_browser.py

A request handler inside the browser answers for the org's hosts: a sign-in page that moves on to
the Setup domain, and two Setup pages whose switches have the names and nesting of the real ones.
Offline tests of the same code are in tests/test_setup_ui.py.
"""
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "scripts" / "setup_ui"), str(REPO / "scripts" / "ai")]
import check_robot_session_urls as scanner  # noqa: E402
import enable_document_builder as step  # noqa: E402
import setup_page  # noqa: E402

SID = "00DSENTINELORG0001!SENTINELSESSIONSENTINELSESSION"
OTP = "SENTINELONETIMEPASSWORD"
FRONTDOOR = f"https://example.my.salesforce.com/secur/frontdoor.jsp?sid={SID}&otp={OTP}&startURL=%2Flightning"
SETUP = "https://example.my.salesforce-setup.com"

SIGN_IN = f"""<title>Loading</title><script>setTimeout(() => location.replace(
  "{SETUP}/lightning/setup/RevenueSettings/home"), 300)</script>"""

SWITCH = """<{tag}><lightning-primitive-input-toggle><div><label>
  <input type="checkbox" name="{name}" data-name="{data}" style="position:absolute;width:1px;height:1px">
  <span style="display:inline-block;width:48px;height:24px;background:#888">switch</span>
</label></div></lightning-primitive-input-toggle></{end}>"""

PAGE = """<title>Setup</title><style>* {{font: 14px sans-serif}}</style>
<div id="mask"></div><div id="root"></div><template id="t">{body}</template><script>
const org = {org};
console.error("page said https://example.my.salesforce.com/x?sid={sid}");
setTimeout(() => {{
  document.getElementById("root").append(document.getElementById("t").content);
  document.querySelectorAll("input").forEach((input) => {{
    const key = input.name || input.dataset.name || input.closest("lightning-input").dataset.name;
    input.disabled = key === "MetadataPreference" && !org.on.DesignDocumentTemplatePreference;
    setTimeout(() => {{ input.checked = org.on[key]; }}, 400);  // "off" until the saved value loads
    input.addEventListener("change", () => fetch(`/save?name=${{key}}&on=${{input.checked}}`, {{method: "POST"}}));
  }});
}}, org.delay);
if (org.prompt) {{
  document.getElementById("mask").innerHTML = `<one-mask style="position:fixed;inset:0;background:#0008;display:block">
    <button style="position:absolute;top:9px;left:9px" onclick="this.parentElement.remove()">Dismiss</button></one-mask>`;
}}
</script>"""


def _switch(name="", data="", tag="lightning-input"):
    return SWITCH.format(tag=tag, end=tag.split()[0], name=name, data=data)


BUILDER = ("<runtime_revenue_admin_console-rev-lifecycle-mgmt-settings><p>Revenue Settings</p><label>"
           + _switch("instantPricingEnabled") + "</label><label>" + _switch("documentBuilderEnabled")
           + "</label></runtime_revenue_admin_console-rev-lifecycle-mgmt-settings>")
DOCGEN = "".join(f"<setup_industries_docgen-preference-toggle><p>{key}</p>{switch}"
                 "</setup_industries_docgen-preference-toggle>" for key, switch in (
                     ("Export", _switch(data="MetadataPreference", tag="div")),
                     ("Design", _switch(tag='lightning-input data-name="DesignDocumentTemplatePreference"')),
                     ("True-Up", _switch(tag='lightning-input data-name="dataTrueUpPreference"'))))


class FakeOrg:
    def __init__(self, on=(), saves=True, prompt=False, missing_loads=0, title=None, sign_ins=None, body=None):
        self.on = {name: name in on for name in ("instantPricingEnabled", "documentBuilderEnabled",
                                                 "MetadataPreference", "DesignDocumentTemplatePreference",
                                                 "dataTrueUpPreference")}
        self.saves, self.prompt, self.missing_loads = saves, prompt, missing_loads
        self.sign_ins = sign_ins or []
        self.body = body or {}
        self.changes, self.opened = [], []

    def answer(self, route, request):
        url = urlsplit(request.url)
        if url.path == "/save":
            query = parse_qs(url.query)
            self.changes.append((query["name"][0], query["on"][0]))
            if self.saves:
                self.on[query["name"][0]] = query["on"][0] == "true"
            return route.fulfill(status=200, body="{}")
        if request.resource_type != "document":
            return route.fulfill(status=404, body="")
        self.opened.append(url.path)
        if url.path == "/secur/frontdoor.jsp":
            html = self.sign_ins.pop(0) if self.sign_ins else SIGN_IN
        else:
            body = self.body.get(url.path) or (BUILDER if "RevenueSettings" in url.path else DOCGEN)
            if self.missing_loads:
                self.missing_loads -= 1
                body = "<p>nothing here</p>"
            html = PAGE.format(body=body, sid=SID, org=json.dumps({"on": self.on, "delay": 300, "prompt": self.prompt}))
            self.prompt = False
        return route.fulfill(status=200, content_type="text/html", body=html)


class SetupUiBrowserTest(unittest.TestCase):
    def run_step(self, org, **seconds):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

        @contextmanager
        def browser():
            with setup_page.open_browser() as real:
                fake = mock.Mock(version=real.version)

                def new_context(**options):
                    context = real.new_context(**options)
                    context.route("**/*", org.answer)
                    return context
                fake.new_context = new_context
                yield fake

        limits = {"PAGE_SECONDS": 4, "SETTLE_SECONDS": 1, "CHANGE_SECONDS": 4, "SAVE_SECONDS": 0.5,
                  "LOGIN_SECONDS": 1, **seconds}
        with mock.patch.multiple(setup_page, **limits), mock.patch("builtins.print") as printed, \
                mock.patch.object(setup_page, "fetch_session_url", return_value=FRONTDOOR):
            code = setup_page.run_step(step.steps, "my-org", self.folder, browser=browser)
        self.printed = "\n".join(str(call.args[0]) for call in printed.call_args_list)
        self.result = json.loads((self.folder / "result.json").read_text())
        timeline = self.folder / "timeline.jsonl"  # absent only when no page opened at all
        self.timeline = [json.loads(row) for row in timeline.read_text().splitlines()] if timeline.exists() else []
        # On every run, whatever happened: no session material in the output or the files.
        for text in [self.printed] + [p.read_text() for p in self.folder.glob("*.json*")]:
            self.assertNotIn(SID, text)
            self.assertNotIn(OTP, text)
        self.assertEqual(scanner.scan_paths([self.folder]), [])
        return code

    def changed(self, org):
        return [name for name, _ in org.changes]

    def test_all_off_are_turned_on_in_order(self):
        org = FakeOrg()
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true"),
                                       ("DesignDocumentTemplatePreference", "true"), ("MetadataPreference", "true")])
        self.assertEqual([(c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("off", True, "on")] * 3)
        self.assertEqual((self.result["engine"], self.result["outcome"]), ("playwright", "passed"))
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 1)

    def test_all_on_clicks_nothing(self):
        org = FakeOrg(on=("documentBuilderEnabled", "MetadataPreference", "DesignDocumentTemplatePreference"))
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [])
        self.assertEqual([(c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("on", False, "on")] * 3)
        # The value loads after the switch appears, so a first look can say "off".
        self.assertIn(False, [row.get("on") for row in self.timeline if row.get("for") == "Document Builder"])
        self.assertEqual(self.timeline[0]["doing"], "signing in")

    def test_change_that_is_not_saved_fails(self):
        org = FakeOrg(saves=False)
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("Document Builder was not on after the page was reloaded", self.result["failure"]["reason"])
        self.assertEqual(self.changed(org), ["documentBuilderEnabled"])
        evidence, = self.result["evidence"]
        self.assertFalse(evidence["page"]["on"])
        self.assertTrue((self.folder / evidence["screenshot"]).is_file())

    def test_prompt_over_the_page_is_dismissed(self):
        org = FakeOrg(prompt=True)
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertIn("Dismissed a Salesforce prompt", " ".join(self.result["warnings"]))
        self.assertIn(1, [row.get("mask") for row in self.timeline])

    def test_mask_without_a_dismiss_button_stops_the_click(self):
        cover = '<one-mask style="position:fixed;inset:0;display:block"></one-mask>'
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER + cover})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("the click on Document Builder did not go through", self.result["failure"]["reason"])
        self.assertEqual(org.changes, [])
        self.assertEqual(self.result["evidence"][0]["page"]["mask"], 1)
        self.assertTrue((self.folder / self.result["evidence"][0]["screenshot"]).is_file())  # shows the mask

    def test_missing_control_is_reloaded_once_and_the_evidence_kept(self):
        org = FakeOrg(missing_loads=1)
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertIn("appeared only after the page was reloaded", " ".join(self.result["warnings"]))
        evidence, = self.result["evidence"]
        self.assertEqual(evidence["page"]["component"], 0)
        self.assertTrue((self.folder / evidence["screenshot"]).is_file())
        self.assertTrue(evidence["console_errors"])

    def test_control_that_never_appears_fails_with_its_evidence(self):
        org = FakeOrg(missing_loads=9)
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("nor after a reload", self.result["failure"]["reason"])
        self.assertEqual(len(self.result["evidence"]), 2)

    def test_component_without_the_control_leaves_its_structure(self):
        path, (control,) = step.PAGES[0]
        inside = f"<p>Settings</p><section>{_switch('other')}</section>"
        # The component's content is in a shadow root, as a Lightning component's is.
        org = FakeOrg(body={path: f"""<{control.component}><template shadowrootmode="open">{inside}</template>
            </{control.component}>"""})
        self.assertEqual(self.run_step(org), 1)
        structure = self.result["evidence"][0]["structure"]
        self.assertIn("other", [row.get("name") for row in structure])
        self.assertIn("Settings", [row.get("text") for row in structure])

    def test_renamed_control_is_in_the_evidence_whichever_component_holds_it(self):
        path, _ = step.PAGES[1]
        org = FakeOrg(on=("documentBuilderEnabled",),
                      body={path: DOCGEN.replace("DesignDocumentTemplatePreference", "RenamedPreference")})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("Design Document Templates did not appear", self.result["failure"]["reason"])
        self.assertIn("RenamedPreference", [row.get("data_name") for row in self.result["evidence"][0]["structure"]])

    def test_two_matches_click_nothing(self):
        path, _ = step.PAGES[0]
        org = FakeOrg(body={path: BUILDER + BUILDER})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("matches 2 elements", self.result["failure"]["reason"])
        self.assertEqual(org.changes, [])

    def test_disabled_control_is_named(self):
        # Design Document Templates does not save, so Salesforce keeps the export switch disabled.
        org = FakeOrg(on=("documentBuilderEnabled",))
        org.on["DesignDocumentTemplatePreference"] = False
        with mock.patch.object(step, "PAGES", ((step.PAGES[1][0], (step.TEMPLATES_EXPORT,)),)):
            org.sign_ins = [SIGN_IN.replace("RevenueSettings", "GeneralSettings")]
            self.assertEqual(self.run_step(org), 1)
        self.assertIn("Document Templates Export is disabled", self.result["failure"]["reason"])

    def test_login_page_gets_one_new_session(self):
        org = FakeOrg(sign_ins=["<title>Login | Salesforce</title>"])
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 2)
        org = FakeOrg(sign_ins=["<title>Login | Salesforce</title>"] * 5)
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("login page", self.result["failure"]["reason"])
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 2)

    def test_password_page_names_the_task(self):
        org = FakeOrg(sign_ins=["<title>Change Your Password | Salesforce</title>"])
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("set_scratch_org_password", self.result["failure"]["reason"])

    def test_no_screenshot_before_the_setup_domain(self):
        org = FakeOrg(sign_ins=["<title>Loading</title><p>stuck</p>"])
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("did not open within", self.result["failure"]["reason"])
        self.assertEqual(list(self.folder.glob("*.png")), [])

    def test_failed_navigation_does_not_show_the_address(self):
        org = FakeOrg()
        org.answer = lambda route, request: route.abort()
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("could not be opened", self.result["failure"]["reason"])
        self.assertIn("net::ERR", self.result["failure"]["detail"])  # what Playwright said, less the address


if __name__ == "__main__":
    unittest.main()
