#!/usr/bin/env python3
"""scripts/setup_ui/ in a real browser, against a faked Salesforce org (no org, no network).

Not part of pr_gate.py, whose environment has no Playwright. .github/workflows/setup-ui-browser.yml
runs it on a pull request that changes what it covers. By hand:

    .venv-ui/bin/python tests/setup_ui/test_setup_ui_browser.py

A request handler inside the browser answers for the org's hosts: a sign-in page that moves on to
the Setup domain, and two Setup pages whose switches have the names and nesting of the real ones.
Offline tests of the same code are in tests/setup_ui/test_setup_ui.py.
"""
import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "scripts" / "setup_ui"), str(REPO / "scripts" / "ai")]
import check_robot_session_urls as scanner  # noqa: E402
import enable_document_builder as step  # noqa: E402
import enable_revenue_insights as insights  # noqa: E402
import scratch_password  # noqa: E402  (setup_page's folder list has scripts/)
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
    const locked = key === "MetadataPreference" && !org.on.DesignDocumentTemplatePreference;
    input.disabled = locked || org.locked_until_loaded;
    // "off" until the saved value loads
    setTimeout(() => {{ input.checked = org.on[key]; input.disabled = locked; }}, org.value_ms);
    const save = (event) => fetch(`/save?name=${{key}}&on=${{event.target.checked}}`, {{method: "POST"}});
    input.addEventListener("change", save);
    if (org.redraw_ms) setTimeout(() => {{  // the page draws the label again, as a new element
      const label = input.closest("label"), copy = label.cloneNode(true);
      copy.querySelector("input").addEventListener("change", save);
      label.replaceWith(copy);
    }}, org.redraw_ms);
  }});
}}, org.delay);
if (org.prompt) {{
  document.getElementById("mask").innerHTML = `<one-mask style="position:fixed;inset:0;background:#0008;display:block">
    <button style="position:absolute;top:9px;left:9px" onclick="this.parentElement.remove()">Dismiss</button></one-mask>`;
}}
if (org.cover) {{  // something without a button that covers the page and goes by itself
  document.getElementById("mask").innerHTML = `<${{org.cover}} style="position:fixed;inset:0;display:block;z-index:9"></${{org.cover}}>`;
  setTimeout(() => document.getElementById("mask").replaceChildren(), org.busy_ms);
}}
if (org.moving) {{  // the page is still being laid out
  const timer = setInterval(() => {{ document.getElementById("root").style.marginTop = Date.now() % 97 + "px"; }}, 10);
  setTimeout(() => clearInterval(timer), org.busy_ms);
}}
document.addEventListener("change", () => {{ for (const end = Date.now() + org.stall_ms; Date.now() < end;); }});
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
# Revenue Insights and, beside it, the Data Cloud switch that is never clicked.
INSIGHTS = ("<runtime_revenue_admin_console-rev-lifecycle-mgmt-settings><p>Revenue Settings</p>" + "".join(
    _switch(name, tag=f'runtime_revenue_admin_console-rev-lifecycle-mgmt-toggle data-name="{name}"')
    for name in ("revenueInsightsEnabled", "revInsightsDataCloudEnabled"))
    + "</runtime_revenue_admin_console-rev-lifecycle-mgmt-settings>")


class FakeOrg:
    def __init__(self, on=(), saves=True, prompt=False, missing_loads=0, title=None, sign_ins=None, body=None,
                 value_ms=400, locked_until_loaded=False, cover="", moving=False, busy_ms=4800, stall_ms=0, redraw_ms=0,
                 loses=(), resets=None):
        self.on = {name: name in on for name in ("instantPricingEnabled", "documentBuilderEnabled",
                                                 "MetadataPreference", "DesignDocumentTemplatePreference",
                                                 "dataTrueUpPreference", "revenueInsightsEnabled",
                                                 "revInsightsDataCloudEnabled")}
        self.saves, self.prompt, self.missing_loads = saves, prompt, missing_loads
        self.sign_ins = sign_ins or []
        self.body = body or {}
        self.page = {"delay": 300, "value_ms": value_ms, "locked_until_loaded": locked_until_loaded,
                     "cover": cover, "moving": moving, "busy_ms": busy_ms, "stall_ms": stall_ms,
                     "redraw_ms": redraw_ms}
        self.resets = resets or {}  # control: another one that Salesforce turns off when it is saved
        self.loses = loses  # controls whose change never reaches the server
        self.changes, self.opened = [], []

    def answer(self, route, request):
        url = urlsplit(request.url)
        if url.path == "/save":
            query = parse_qs(url.query)
            self.changes.append((query["name"][0], query["on"][0]))
            if self.saves and query["name"][0] not in self.loses:
                self.on[query["name"][0]] = query["on"][0] == "true"
                self.on.update({name: False for name in [self.resets.get(query["name"][0])] if name})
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
            html = PAGE.format(body=body, sid=SID, org=json.dumps({**self.page, "on": self.on, "prompt": self.prompt}))
            self.prompt = False
        return route.fulfill(status=200, content_type="text/html", body=html)


def setUpModule():
    # The suite drives the browser that is in .venv-ui; one that the workstation names would replace it.
    env = mock.patch.dict(os.environ)
    env.start()
    unittest.addModuleCleanup(env.stop)
    os.environ.pop("CHROME_BINARY", None)


class SetupUiBrowserTest(unittest.TestCase):
    def run_step(self, org, named=None, steps=step.steps, **seconds):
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
            code = setup_page.run_step(steps, "my-org", self.folder, browser=browser, **(named or {}))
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

    # The next three: `read` decides "off" about 2.5 s after the page opens, before the saved value has loaded.
    ALL_ON = ("documentBuilderEnabled", "MetadataPreference", "DesignDocumentTemplatePreference")

    def assert_nothing_clicked(self, org):
        self.assertEqual(org.changes, [])
        self.assertTrue(all(org.on[name] for name in self.ALL_ON))
        self.assertEqual([(c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("on", False, "on")] * len(self.result["controls"]))
        self.assertTrue(self.result["controls"])

    def test_value_that_loads_late_on_a_disabled_switch_is_not_clicked_off(self):
        org = FakeOrg(on=self.ALL_ON, value_ms=3500, locked_until_loaded=True)
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assert_nothing_clicked(org)
        self.assertIn("showed off at first and on by the time of the click", " ".join(self.result["warnings"]))

    def test_value_that_loads_while_the_click_waits_is_not_clicked_off(self):
        # Playwright holds the label it found while something covers it or it moves; the value loads meanwhile.
        for busy in ({"cover": "one-mask"}, {"cover": "lightning-spinner"}, {"cover": "div"}, {"moving": True}):
            with self.subTest(busy), mock.patch.object(step, "PAGES", step.PAGES[:1]):
                org = FakeOrg(on=self.ALL_ON, value_ms=4000, **busy)
                self.assertEqual(self.run_step(org), 0, self.printed)
                self.assert_nothing_clicked(org)

    def test_value_that_loads_after_the_click_stays_on(self):
        org = FakeOrg(on=self.ALL_ON, value_ms=3800)
        self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertNotIn("false", [value for _, value in org.changes])
        self.assertEqual([c["after_reload"] for c in self.result["controls"]], ["on"] * 3)

    def test_click_that_changes_nothing_is_recorded_as_a_click(self):
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER})
        dead = "document.addEventListener('click', (event) => event.preventDefault(), true)"
        org.body[step.PAGES[0][0]] += f"<script>{dead}</script>"
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("was clicked but did not turn on", self.result["failure"]["reason"])
        self.assertEqual([(c["before"], c["clicked"]) for c in self.result["controls"]], [("off", True)])

    def test_label_that_is_drawn_again_before_the_click_is_clicked_once(self):
        org = FakeOrg(cover="div", redraw_ms=4000)
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])

    def test_click_that_the_page_lost_is_not_recorded_and_is_repeated(self):
        lose = """<script>let lost; addEventListener("mousedown", (event) => {  // drawn again before the button is up
            const label = event.target.closest("label"); if (lost || !label) return;
            lost = label; label.replaceWith(label.cloneNode(true));
            document.querySelector("[name=documentBuilderEnabled]").addEventListener("change", (e) =>
              fetch(`/save?name=documentBuilderEnabled&on=${e.target.checked}`, {method: "POST"}));
        }, true)</script>"""
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER + lose})
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])
        self.assertEqual(self.result["controls"][0]["clicked"], True)

    def test_click_that_never_arrives_is_not_recorded_as_one(self):
        swallow = """<script>addEventListener('click', (event) => {
            event.stopImmediatePropagation(); event.preventDefault(); }, true)</script>"""
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER + swallow})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("the click on Document Builder did not go through", self.result["failure"]["reason"])
        self.assertEqual(self.result["controls"][0]["clicked"], False)

    def test_click_that_only_the_switch_saw_is_not_repeated(self):
        # The page stops the event before it reaches the label, but the label still turns the switch on.
        hide = "<script>addEventListener('click', (event) => event.stopImmediatePropagation(), true)</script>"
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER + hide})
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])
        # Neither "clicked" nor "not clicked" would be known to be true.
        row, = self.result["controls"]
        self.assertEqual((row["before"], row["clicked"], row["after_reload"]), ("off", None, "on"))
        self.assertIn("cannot be told", " ".join(self.result["warnings"]))
        # The same when Playwright then reports a problem: that does not mean that there was no click.
        org = FakeOrg(body={step.PAGES[0][0]: BUILDER + hide}, stall_ms=6000)
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])
        self.assertIsNone(self.result["controls"][0]["clicked"])

    def check_with(self, script):
        """What ``--check`` says when CHROME_BINARY names this shell script."""
        browser = Path(self.enterContext(tempfile.TemporaryDirectory())) / "chrome"
        browser.write_text(f"#!/bin/sh\n{script}\n")
        browser.chmod(0o755)
        with mock.patch.dict("os.environ", {"CHROME_BINARY": str(browser)}), mock.patch("builtins.print") as printed, \
                mock.patch.object(setup_page, "LAUNCH_SECONDS", 2):
            self.assertEqual(setup_page.check_installed(), 4)
        line, = printed.call_args.args
        self.assertIn("named by CHROME_BINARY did not start", line)
        self.assertNotIn("\n", line)
        self.assertNotIn("--disable-", line)  # the 2 KB of options it was started with
        return line

    def test_a_browser_that_does_not_start_says_why(self):
        noise = "\n".join(f"echo '[1:1:1227/101010.{n}:ERROR:dbus/bus.cc:408] Failed to connect to the bus: Failed to connect "
                          "to socket /run/dbus/system_bus_socket: No such file or directory' >&2" for n in range(100, 140))
        self.assertIn("libnss3.so", self.check_with(f"{noise}\necho 'error while loading libnss3.so' >&2; exit 127"))
        # A crash prints its reason between other messages and the stack.
        line = self.check_with(f"{noise}\necho 'FATAL: GPU process is not usable' >&2\n{noise}\nexit 1")
        self.assertEqual(line.count("GPU process is not usable"), 1)  # Playwright gives the output twice
        self.assertIn("exitCode=3", self.check_with("exit 3"))
        self.assertIn("SIGKILL", self.check_with("kill -9 $$"))

    def test_a_browser_that_hangs_says_why_before_the_task_stops_waiting(self):
        line = self.check_with("echo 'waiting for the profile lock' >&2; exec sleep 300")
        self.assertIn("waiting for the profile lock", line)
        self.assertIn("Timeout 2000ms", line)  # LAUNCH_SECONDS, not Playwright's own limit

    def test_label_without_its_checkbox_is_not_clicked(self):
        inner = '<x-box><template shadowrootmode="open"><input type="checkbox" name="documentBuilderEnabled"></template></x-box>'
        path, (control,) = step.PAGES[0]
        org = FakeOrg(body={path: f"""<{control.component}><lightning-primitive-input-toggle><label>{inner}</label>
            </lightning-primitive-input-toggle></{control.component}>"""})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("did not go through", self.result["failure"]["reason"])
        self.assertIn("no checkbox", self.result["failure"]["detail"])

    def test_click_that_lands_on_the_checkbox_itself(self):
        path = step.PAGES[0][0]
        body = BUILDER.replace("width:1px;height:1px", "width:48px;height:24px;margin:0;opacity:0")
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            org = FakeOrg(body={path: body})
            self.assertEqual(self.run_step(org), 0, self.printed)
            self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])
            org = FakeOrg(on=self.ALL_ON, value_ms=4000, cover="div", body={path: body})
            self.assertEqual(self.run_step(org), 0, self.printed)
            self.assert_nothing_clicked(org)

    def test_control_that_goes_away_is_not_called_disabled(self):
        # After the read (about 2.5 s) and before the click, which waits for the cover.
        gone = "<script>setTimeout(() => document.getElementById('root').replaceChildren(), 3500)</script>"
        org = FakeOrg(locked_until_loaded=True, value_ms=9000, body={step.PAGES[0][0]: BUILDER + gone})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("Document Builder disappeared", self.result["failure"]["reason"])

    def test_click_that_arrived_is_recorded_when_the_page_then_stalls(self):
        org = FakeOrg(stall_ms=5000)  # longer than the click may take
        with mock.patch.object(step, "PAGES", step.PAGES[:1]):
            self.assertEqual(self.run_step(org), 0, self.printed)
        self.assertEqual(org.changes, [("documentBuilderEnabled", "true")])
        self.assertEqual([(c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("off", True, "on")])

    def test_control_that_a_later_change_turned_off_is_found(self):
        org = FakeOrg(resets={"MetadataPreference": "DesignDocumentTemplatePreference"})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("Design Document Templates was not on after the page was reloaded", self.result["failure"]["reason"])

    def test_page_text_is_redacted_before_it_is_cut(self):
        path, (control,) = step.PAGES[0]
        org = FakeOrg(body={path: f"<{control.component}><p>{'x' * 100} {OTP}</p></{control.component}>"})
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("xxxx", (self.folder / "result.json").read_text())
        self.assertNotIn(OTP[:8], (self.folder / "result.json").read_text())

    def test_lost_change_names_its_own_control(self):
        org = FakeOrg(loses=("DesignDocumentTemplatePreference",))
        self.assertEqual(self.run_step(org), 1)
        self.assertIn("Design Document Templates was not on after the page was reloaded", self.result["failure"]["reason"])
        self.assertEqual(self.changed(org), ["documentBuilderEnabled", "DesignDocumentTemplatePreference"])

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

    # Revenue Insights: one switch, and the Data Cloud switch beside it untouched.
    def insights_org(self, body=INSIGHTS, **options):
        return FakeOrg(body={insights.PAGES[0][0]: body}, **options)

    def test_revenue_insights_off_is_turned_on_and_data_cloud_is_left_alone(self):
        org = self.insights_org()
        self.assertEqual(self.run_step(org, steps=insights.steps), 0, self.printed)
        self.assertEqual(org.changes, [("revenueInsightsEnabled", "true")])
        self.assertFalse(org.on["revInsightsDataCloudEnabled"])
        self.assertEqual([(c["name"], c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("Revenue Insights", "off", True, "on")])

    def test_revenue_insights_already_on_clicks_nothing(self):
        org = self.insights_org(on=("revenueInsightsEnabled",))
        self.assertEqual(self.run_step(org, steps=insights.steps), 0, self.printed)
        self.assertEqual(org.changes, [])
        self.assertEqual([(c["before"], c["clicked"], c["after_reload"]) for c in self.result["controls"]],
                         [("on", False, "on")])

    def test_revenue_insights_that_loads_late_is_not_clicked_off(self):
        org = self.insights_org(on=("revenueInsightsEnabled",), value_ms=3500, locked_until_loaded=True)
        self.assertEqual(self.run_step(org, steps=insights.steps), 0, self.printed)
        self.assertEqual(org.changes, [])
        self.assertTrue(org.on["revenueInsightsEnabled"])

    def test_missing_revenue_insights_fails_and_clicks_nothing(self):
        org = self.insights_org(body=INSIGHTS.replace('name="revenueInsightsEnabled"', 'name="renamed"'))
        self.assertEqual(self.run_step(org, steps=insights.steps), 1)
        self.assertIn("Revenue Insights did not appear", self.result["failure"]["reason"])
        self.assertEqual(org.changes, [])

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

    PASSWORD_PAGE = "<title>Change Your Password | Salesforce</title><input type=password>"

    def ask_for_password(self, org, scratch_org="my-scratch", env=None):
        """Run the step with a stand-in for the command that sets the password; return its calls."""
        with mock.patch.dict("os.environ", env or {}), mock.patch.object(scratch_password, "_ran", False), \
                mock.patch.object(scratch_password, "_run_task") as run:
            self.code = self.run_step(org, {"scratch_org": scratch_org} if scratch_org else None)
        return [call.args for call in run.call_args_list]

    def test_password_page_runs_the_task_once_and_opens_a_new_session(self):
        org = FakeOrg(sign_ins=[self.PASSWORD_PAGE])
        self.assertEqual(self.ask_for_password(org), [("my-scratch",)])
        self.assertEqual(self.code, 0, self.printed)
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 2)

    def test_password_page_that_stays_names_the_task(self):
        org = FakeOrg(sign_ins=[self.PASSWORD_PAGE] * 5)
        self.assertEqual(len(self.ask_for_password(org)), 1)
        self.assertEqual(self.code, 1)
        self.assertIn("set_scratch_org_password", self.result["failure"]["reason"])
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 2)

    def test_password_page_without_a_scratch_org_stops_at_once(self):
        org = FakeOrg(sign_ins=[self.PASSWORD_PAGE] * 5)
        self.assertEqual(self.ask_for_password(org, scratch_org=None), [])
        self.assertEqual(self.code, 1)
        self.assertIn("set_scratch_org_password", self.result["failure"]["reason"])
        self.assertEqual(org.opened.count("/secur/frontdoor.jsp"), 1)

    def test_an_org_named_in_the_environment_is_ignored(self):
        # Left in a shell, it need not be the org that the browser is in.
        org = FakeOrg(sign_ins=[self.PASSWORD_PAGE] * 5)
        left_over = {"RLM_" + "SCRATCH_ORG": "left-over", "SCRATCH_ORG": "left-over"}  # the first was read once
        self.assertEqual(self.ask_for_password(org, scratch_org=None, env=left_over), [])
        self.assertEqual(self.code, 1)
        self.assertIn("not started for a scratch org", self.result["failure"]["reason"])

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
