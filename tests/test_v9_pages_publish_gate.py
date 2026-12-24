"""Fail closed if a Production Pages workflow regains an automatic publish path."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
PUBLISH_GUARD = "github.event_name == 'workflow_dispatch' && inputs.publish == true"


def block(source, header, indent=0):
    lines = source.splitlines()
    prefix = " " * indent + header
    start = next(i for i, line in enumerate(lines) if line == prefix)
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= indent), len(lines))
    return "\n".join(lines[start + 1:end])


def events(source):
    return set(re.findall(r"^  ([a-z_]+):", block(source, "on:"), re.MULTILINE))


def publish_input(source):
    dispatch = block(block(source, "on:"), "workflow_dispatch:", 2)
    publish = block(dispatch, "publish:", 6)
    return "type: boolean" in publish and "default: false" in publish and "required: true" in publish


class PagesPublishGateTest(unittest.TestCase):
    def test_global_validation_events_and_manual_publish_gate(self):
        source = (WORKFLOWS / "deploy-v9-global-mac-preview.yml").read_text()
        self.assertEqual(events(source), {"pull_request", "push", "schedule", "workflow_dispatch"})
        self.assertTrue(publish_input(source))
        build = block(block(source, "jobs:"), "build-deploy:", 2)
        deploy = block(block(source, "jobs:"), "deploy:", 2)
        for name in ("Configure Pages", "Upload V9 global preview"):
            step = block(build, "- name: " + name, 6)
            self.assertIn("        if: " + PUBLISH_GUARD, step)
        self.assertIn("    if: " + PUBLISH_GUARD, deploy)
        for command in ("v9-shell-grouping.test.mjs", "v9-tariff-lanes.test.mjs",
                        "v9-ocpi-component-coverage.test.mjs", "v9-congestion-soc80.test.mjs",
                        "electroverse-rich-pricing.test.mjs", "runtime-browser-journey-global.mjs"):
            self.assertIn(command, build)
        if (ROOT / "tests/v9-pricing-time-zone.test.mjs").exists():
            self.assertIn("node production/tests/v9-pricing-time-zone.test.mjs", build)
        concurrency = block(source, "concurrency:")
        self.assertIn("v9-global-pages-publish", concurrency)
        self.assertIn("v9-global-validation-", concurrency)
        self.assertNotIn("group: v9-iphone-preview", concurrency)
        self.assertIn("cancel-in-progress: ${{ github.event_name != 'workflow_dispatch' || inputs.publish != true }}", concurrency)

    def test_legacy_iphone_has_no_automatic_pages_event(self):
        source = (WORKFLOWS / "deploy-v9-iphone-preview.yml").read_text()
        self.assertEqual(events(source), {"workflow_dispatch"})
        self.assertTrue(publish_input(source))
        deploy = block(block(source, "jobs:"), "deploy:", 2)
        self.assertIn("    if: " + PUBLISH_GUARD, deploy)
        concurrency = block(source, "concurrency:")
        self.assertIn("group: v9-global-pages-publish", concurrency)
        self.assertIn("cancel-in-progress: false", concurrency)

    def test_exact_pinned_snapshot_requires_manual_publish(self):
        source = (WORKFLOWS / "publish-v9-pinned-pages.yml").read_text()
        self.assertEqual(events(source), {"workflow_dispatch", "pull_request"})
        self.assertTrue(publish_input(source))
        candidate = block(block(source, "jobs:"), "candidate:", 2)
        deploy = block(block(source, "jobs:"), "deploy:", 2)
        for name in ("Configure GitHub Pages", "Upload exact pinned snapshot"):
            step = block(candidate, "- name: " + name, 6)
            self.assertIn("        if: " + PUBLISH_GUARD, step)
        self.assertIn("    if: " + PUBLISH_GUARD, deploy)
        self.assertIn("python scripts/validate_built_snapshot.py", candidate)
        self.assertIn("python production/scripts/verify_candidate_manifest.py", candidate)
        self.assertIn("artifact_name: v9-pinned-pages-${{ github.run_attempt }}", deploy)

    def test_guarded_reve_pages_only_uses_explicit_prepare_run(self):
        source = (WORKFLOWS / "deploy-exact-reve-ui-handoff.yml").read_text()
        self.assertEqual(events(source), {"workflow_dispatch"})
        self.assertIn("prep_run_id:", block(source, "on:"))
        self.assertIn("group: v9-global-pages-publish", block(source, "concurrency:"))
        deploy = block(block(source, "jobs:"), "deploy:", 2)
        self.assertIn("group: v9-public-data-publication", deploy)
        self.assertIn("github.ref == 'refs/heads/main' && github.run_attempt == 1", deploy)
        before, after = deploy.split("- uses: actions/deploy-pages@", 1)
        self.assertIn("Final under-lock Spain and main compare-and-swap", before)
        self.assertIn("--check-current --receipt", before)
        self.assertIn("Verify live shell bytes and engine", after)
        self.assertNotIn("publish_v9_public_data", deploy)

    def test_exact_tcc_cutover_is_dormant_by_default_and_dual_locked(self):
        source = (WORKFLOWS / "deploy-verified-tcc-handoff.yml").read_text()
        self.assertEqual(events(source), {"workflow_dispatch", "pull_request"})
        self.assertIn("permissions: {}", source)
        dispatch = block(block(source, "on:"), "workflow_dispatch:", 2)
        mode = block(dispatch, "mode:", 6)
        self.assertIn("default: preflight", mode)
        self.assertIn("options: [preflight, cutover]", mode)
        prepare = block(block(source, "jobs:"), "prepare:", 2)
        self.assertEqual(block(prepare, "permissions:", 4).splitlines(),
                         ["      actions: read", "      contents: read"])
        self.assertNotRegex(prepare, r"actions/(?:deploy-pages|upload-pages-artifact)@")
        self.assertNotIn("git push", prepare)
        self.assertNotIn("environment:", prepare)
        self.assertIn("guarded_tcc_exact_release.py prepare", prepare)
        cutover = block(block(source, "jobs:"), "cutover:", 2)
        cond = cutover.split("    needs:", 1)[0]
        for requirement in (
            "github.repository == 'yass3705/tesla-charge-companion-production'",
            "github.ref == 'refs/heads/main'",
            "github.event_name == 'workflow_dispatch'",
            "github.run_attempt == 1",
            "inputs.mode == 'cutover'",
            "vars.TCC_EXACT_RELEASE_ENABLED == 'true'",
            "inputs.approved_site_manifest != ''",
            "inputs.approved_public_manifest != ''",
            "inputs.expected_public_tip != ''",
            "inputs.approved_reve_frontier != ''",
        ):
            self.assertIn(requirement, cond)
        self.assertIn("v9-global-pages-publish", block(source, "concurrency:"))
        self.assertIn("group: v9-public-data-publication", cutover)
        self.assertEqual(source.count("actions/deploy-pages@"), 1)
        self.assertIn("name: github-pages", cutover)
        before, after = cutover.split("actions/deploy-pages@", 1)
        self.assertLess(before.index("guarded_tcc_exact_release.py pre-deploy"),
                        before.index("actions/upload-pages-artifact@"))
        self.assertLess(before.index("actions/upload-pages-artifact@"),
                        before.index("Wait for the exact Pages artifact"))
        self.assertIn("Verify official Pages hashes and select matching signed data", after)
        self.assertIn("guarded_tcc_exact_release.py publish", after)

    def test_native_shell_only_pages_requires_verified_owner_prep_and_exact_cas(self):
        source = (WORKFLOWS / "electra-direct-exact-shell-deploy.yml").read_text()
        self.assertEqual(events(source), {"workflow_dispatch"})
        self.assertIn("permissions: {}", source)
        prep = block(block(block(source, "on:"), "workflow_dispatch:", 2), "prep_run_id:", 6)
        self.assertIn("required: true", prep)
        self.assertIn("type: string", prep)
        deploy = block(block(source, "jobs:"), "deploy:", 2)
        for requirement in ("github.repository == 'yass3705/tesla-charge-companion-production'",
                            "github.ref == 'refs/heads/main'", "github.run_attempt == 1",
                            "group: v9-public-data-publication", "name: github-pages"):
            self.assertIn(requirement, deploy)
        self.assertIn("group: v9-global-pages-publish", block(source, "concurrency:"))
        self.assertEqual(source.count("actions/deploy-pages@"), 1)
        before, after = deploy.split("actions/deploy-pages@", 1)
        for requirement in ('"$OWNER" == yass3705', 'Verify native owner exact successful dry-run receipt',
                            'electra-direct-exact-shell-review.yml', 'prepare_exact_shell_data.py verify',
                            'Shared-lock check of exact signed parent and actually served shell',
                            'Final exact CAS before Pages', 'refs/heads/v9-public-data'):
            self.assertIn(requirement, before)
        for requirement in ('Verify new shell actually served, preserving exact runtime and data',
                            'check_electra_direct_deployed_engine.sh',
                            'Rebind public data engine only under exact current-parent CAS',
                            'prepare_exact_shell_data.py check-current',
                            '== data-manifest.json', 'git -C "$work" push origin HEAD:refs/heads/v9-public-data'):
            self.assertIn(requirement, after)
        self.assertNotIn("publish_v9_public_data", deploy)
        self.assertNotIn("force-push", deploy)

    def test_all_pages_actions_are_covered(self):
        pages = {path.name for path in WORKFLOWS.glob("*.yml")
                 if "actions/deploy-pages@" in path.read_text()}
        self.assertEqual(pages, {"deploy-v9-global-mac-preview.yml", "deploy-v9-iphone-preview.yml", "publish-v9-pinned-pages.yml",
                                 "deploy-exact-reve-ui-handoff.yml", "deploy-verified-tcc-handoff.yml", "electra-direct-exact-shell-deploy.yml"})


if __name__ == "__main__":
    unittest.main()
