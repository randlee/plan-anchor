"""plugins/sc-plan-anchor/install.py: rendering, destinations, ownership, upgrades, tracker switching, envelope.

Tests that render need the sc-compose wheel on PyPI and
PyYAML; without them they skip with the reason. CI's installer job sets
PLAN_ANCHOR_REQUIRE_SC_COMPOSE=1, which turns those skips into failures.
"""

import contextlib
import fnmatch
import hashlib
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from child_support import run_test_child
import sys
import tempfile
import tomllib
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins" / "sc-plan-anchor"
TEMPLATES = PLUGIN / "install" / "templates"
INSTALLER = PLUGIN / "install.py"
GENERATOR = ROOT / "scripts" / "gen_install_data.py"
VERSION = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))["version"]
REQUIRE = os.environ.get("PLAN_ANCHOR_REQUIRE_SC_COMPOSE") == "1"
_SUBPROCESS_TIMEOUT_SECONDS = 60
ALLOWED_PYTHON_INVOCATIONS = ("python3 -c", "which python3")
PYTHON_COMMAND = re.compile(r"(?<![\w/.-])python(?:3)?\s+(?P<arg>\"[^\"]*\"|'[^']*'|\S+)")


def python_plugin_script_invocations(text):
    """Find direct Python launches of plugin scripts, allowing inline probes and interpreter lookup."""
    found = []
    for line in text.splitlines():
        if any(allowed in line for allowed in ALLOWED_PYTHON_INVOCATIONS):
            continue
        for match in PYTHON_COMMAND.finditer(line):
            argument = match.group("arg").strip("\"'")
            if ".py" in argument or argument.startswith("$") or "<runtime.script>" in argument:
                found.append(line.strip())
    return found


def _run_subprocess(*popenargs, **kwargs):
    """Run one test child with a bound and no access to the test runner's stdin."""
    kwargs["timeout"] = _SUBPROCESS_TIMEOUT_SECONDS
    kwargs["stdin"] = subprocess.DEVNULL
    return run_test_child(*popenargs, **kwargs)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


inst = _load("sc_plan_anchor_install", INSTALLER)
gen = _load("gen_install_data", GENERATOR)


def _missing_deps():
    missing = []
    for module in ("yaml", "sc_compose"):
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(module)
    if "sc_compose" not in missing and isinstance(inst.check_sc_compose(), inst.Err):
        missing.append("sc_compose (version outside >=1.10.1)")
    return missing


MISSING = _missing_deps()
SKIP_REASON = (f"needs {', '.join(MISSING)}: uv run --script plugins/sc-plan-anchor/install.py "
               "(sc-compose must be installed); CI's installer job runs these")


def needs_wheel(cls):
    if MISSING and REQUIRE:
        raise RuntimeError(f"PLAN_ANCHOR_REQUIRE_SC_COMPOSE=1 but {SKIP_REASON}")
    return unittest.skipIf(bool(MISSING), SKIP_REASON)(cls)


def _git(*args, cwd=ROOT):
    return _run_subprocess(["git", "-C", str(cwd), *args], capture_output=True, check=True).stdout


def _has_commit(rev):
    return _run_subprocess(["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
                           capture_output=True).returncode == 0


class InstallerPythonFloorTests(unittest.TestCase):
    def test_inline_script_metadata_requires_python_311_without_upper_cap(self):
        source = INSTALLER.read_text(encoding="utf-8")
        match = re.search(r"(?m)^# /// script\n((?:#.*\n)*?)# ///$", source)
        self.assertIsNotNone(match, "installer must have a PEP 723 script block")
        metadata = tomllib.loads("\n".join(line.removeprefix("# ") for line in match.group(1).splitlines()))
        self.assertEqual(metadata["requires-python"], ">=3.11")
        self.assertIn("sc-compose>=1.10.1", metadata["dependencies"])
        self.assertIn("sc-decidr==0.6.5", metadata["dependencies"])

    def test_sc_compose_requires_1_10_1_without_an_upper_bound(self):
        from importlib import metadata
        for version, expected in (("1.10.0", inst.Err), ("1.10.1", inst.Ok), ("2.0.0", inst.Ok)):
            with self.subTest(version=version), mock.patch.object(metadata, "version", return_value=version):
                with mock.patch.object(inst.importlib, "import_module", return_value=object()):
                    self.assertIsInstance(inst.check_sc_compose(), expected)


class SubprocessRunnerTests(unittest.TestCase):
    def test_child_processes_get_bounded_timeout_and_closed_stdin(self):
        completed = subprocess.CompletedProcess(["example"], 0)
        with mock.patch.object(subprocess, "run", return_value=completed) as run:
            result = _run_subprocess(["example"], timeout=None, stdin=None)

        self.assertIs(result, completed)
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["timeout"], _SUBPROCESS_TIMEOUT_SECONDS)
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_timeout_fails_without_retry(self):
        timeout = subprocess.TimeoutExpired(["example"], _SUBPROCESS_TIMEOUT_SECONDS)
        with mock.patch.object(subprocess, "run", side_effect=timeout) as run:
            with self.assertRaisesRegex(AssertionError, "test child timed out"):
                _run_subprocess(["example"])

        run.assert_called_once()


def sha(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- single-tracker text

# Whole-word tracker names, including example ids such as bd-42; a path segment
# (scripts/bd_x.py, .beads/) is not a mention.
BD_WORD = re.compile(r"(?<![\w./<-])bd(?!\w)")
BR_WORD = re.compile(r"(?<![\w./<-])br(?!\w)")
# Installed files that may name both trackers, each with its reason. Every
# other installed file (prompt text, scripts and data alike) names only the
# selected one. This is the whole allow-list; the scripts are rendered too.
MIXED_BY_DESIGN = {
    "references/installation-and-troubleshooting.md": "the install guide explains choosing and switching trackers",
}
# Installed .md and .py files copied verbatim instead of rendered from a .j2
# template, each with its reason. Empty: every one is rendered for one tracker.
VERBATIM_MD_PY = {}


def mixed_by_design(rel):
    return any(fnmatch.fnmatchcase(rel, pattern) for pattern in MIXED_BY_DESIGN)


def other_tracker_mentions(text, tracker):
    """Lines of an installed .md that name the other tracker (allow-list applied)."""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        if tracker == "br":
            if BD_WORD.search(line):
                hits.append((number, line))
        elif BR_WORD.search(line):
            hits.append((number, line))
    return hits


class TempRepo:
    """A git repository with an optional .beads/ workspace."""

    def __init__(self, test, beads=None):
        self.dir = tempfile.TemporaryDirectory()
        test.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name).resolve()
        _run_subprocess(["git", "init", "-q", str(self.root)], check=True)
        if beads is not None:
            self.beads(beads)

    def beads(self, backend):
        shutil.rmtree(self.root / ".beads", ignore_errors=True)
        if backend is None:
            return
        (self.root / ".beads").mkdir()
        (self.root / ".beads" / "metadata.json").write_text(json.dumps({"backend": backend}), encoding="utf-8")

    def path(self, rel):
        return self.root / rel

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.root).parts}


def fake_which(name):
    return f"/fake/bin/{name}"


class FakeRun:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, cwd=None, **kwargs):
        self.calls.append(list(argv))
        (Path(cwd) / ".beads").mkdir(exist_ok=True)
        (Path(cwd) / ".beads" / "metadata.json").write_text('{"backend": "sqlite"}', encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, "", "")


def run_install(repo, tracker=None, targets=("claude",), **kw):
    run = kw.pop("run", FakeRun())
    opts = inst.Options(dest=repo.root, tracker=tracker, targets=list(targets), **kw)
    return inst.install(opts, which=fake_which, run=run)


# ---------------------------------------------------------------- rendering


@needs_wheel
class RenderingTests(unittest.TestCase):
    def setUp(self):
        import sc_compose
        self.sc = sc_compose
        package = inst.load_package()
        self.assertIsInstance(package, inst.Ok, getattr(package, "error", None))
        self.package = package.value
        self.renderer = inst.Renderer(sc_compose, self.package)

    def render(self, template, tracker):
        out = inst.render_template(self.sc, template, tracker, VERSION)
        self.assertIsInstance(out, inst.Ok, getattr(out, "error", None))
        return out.value

    def test_render_translates_sc_error_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.md.j2"
            bad.write_text("---\nname: bad\nversion: 1.0.0\nformat: markdown\nrequired_variables:\n  - tracker\n---\n"
                           "{{ tracker }} {{ missing }}\n", encoding="utf-8")
            request = self.sc.ComposeRequest.create(
                str(bad.parent), self.sc.ComposeMode.file(str(bad)),
                vars_input={"tracker": "br", "version": VERSION},
                policy=self.sc.ComposePolicy.create(strict_undeclared_variables=True))
            self.assertIsInstance(self.sc.compose_file(request), self.sc.ScError)
            out = inst.render_template(self.sc, bad, "br", VERSION)
            self.assertIsInstance(out, inst.Err)
            self.assertEqual(out.error.code, "RENDER.FAILED")
            self.assertIn("missing", out.error.message)

    def test_render_stops_at_each_sc_error(self):
        class ScError:
            message = "injected stage error"

        template = TEMPLATES / "skills" / "plan-anchoring" / "SKILL.md.j2"
        for stage in range(4):
            with self.subTest(stage=stage):
                composer = mock.Mock(ScError=ScError)
                calls = (composer.ComposeMode.file, composer.ComposePolicy.create,
                         composer.ComposeRequest.create, composer.compose_file)
                calls[stage].return_value = ScError()
                out = inst.render_template(composer, template, "br", VERSION)
                self.assertIsInstance(out, inst.Err)
                self.assertEqual(out.error.code, "RENDER.FAILED")
                self.assertIn("injected stage error", out.error.message)
                self.assertEqual([call.call_count for call in calls], [int(i <= stage) for i in range(4)])

    def test_plugin_ships_only_the_installer_skill_and_no_rendered_tree(self):
        self.assertEqual(sorted(p.name for p in (PLUGIN / "skills").iterdir()), ["plan-anchor-installer"])
        for gone in (".claude", ".codex", ".cursor", "skills/plan-anchoring", "install/manifest.json"):
            self.assertFalse((PLUGIN / gone).exists(), gone)
        with self.assertRaises(ValueError):  # there is no neutral render any more
            inst.render_template(self.sc, TEMPLATES / "skills" / "plan-anchoring" / "SKILL.md.j2", "neutral", VERSION)

    def test_every_prompt_source_is_a_template(self):
        """Every .md and .py the skill installs is rendered for one tracker; none is copied verbatim."""
        copied_md = [rel for rel in self.package.skill if rel.endswith(".md") and rel not in self.package.rendered]
        self.assertEqual(copied_md, [])
        copied_py = [rel for rel in self.package.skill if rel.endswith(".py") and rel not in self.package.rendered]
        self.assertEqual(copied_py, [])
        source = TEMPLATES / "skills" / "plan-anchoring"
        expected = {"SKILL.md", "assets/templates/anchor-questions-bead.md", "assets/templates/intent.md", "assets/triage/README.md",
                    "assets/examples/plan-anchor-repo-guidelines.example.md"}
        expected |= {f"references/{p.name[:-len('.j2')]}" for p in (source / "references").iterdir()}
        expected |= {f"scripts/{p.name[:-len('.j2')]}" for p in (source / "scripts").iterdir()}
        self.assertEqual(len([r for r in expected if r.startswith("scripts/")]), 9)
        expected.add(inst.CLIENT)  # rendered from the sc-decidr wheel's template
        self.assertEqual(set(self.package.rendered), expected)
        self.assertEqual(len([r for r in expected if r.startswith("references/")]), 26)
        self.assertEqual(sorted(self.package.agents), ["anchor-cleanup-proposer.md", "anchor-plan-review.md", "anchor-sprint-review.md", "anchor-tuning.md"])

    def test_every_template_renders_strictly_for_each_tracker(self):
        templates = [t for t in sorted(TEMPLATES.rglob("*.j2")) if inst.is_install_template(t)]
        self.assertEqual(len(templates), 4 + 5 + 26 + 9)  # agents, SKILL.md + 4 assets templates (incl. triage README, guidelines example), references, scripts
        for template in templates:
            for tracker in inst.RENDERINGS:
                with self.subTest(template=template.relative_to(TEMPLATES), tracker=tracker):
                    rendered = self.render(template, tracker)
                    self.assertEqual(python_plugin_script_invocations(rendered), [])

        change_report = TEMPLATES / "skills" / "plan-anchoring" / "references" / "change-report.md.j2"
        rendered = self.render(change_report, "br")
        regression = rendered.replace('uv run --script "$R"', 'python3 "$R"', 1)
        self.assertTrue(python_plugin_script_invocations(regression), "the scanner must catch a Python change-report launch")

    def test_installer_imports_the_neutral_scripts_exactly_as_installed(self):
        """install.py loads result.py and plan_anchor_paths.py from their templates' bodies: the same bytes it installs."""
        for name in ("result", "plan_anchor_paths"):
            template = TEMPLATES / "skills" / "plan-anchoring" / "scripts" / f"{name}.py.j2"
            body = inst.template_body(template.read_text(encoding="utf-8"))
            for token in inst.TEMPLATE_SYNTAX:
                self.assertNotIn(token, body)
            for tracker in inst.TRACKERS:
                with self.subTest(script=name, tracker=tracker):
                    self.assertEqual(self.render(template, tracker), body)

    def test_runtime_scripts_render_pep723_dependencies(self):
        expected = {
            "jev_judge.py": ["pyyaml", "sc-decidr==0.6.5"],
            "change_report.py": ["pyyaml", "sc-decidr==0.6.5"],
            "anchor_tracker.py": ["pyyaml"],
            "plan_anchor_settings.py": ["pyyaml"],
        }
        scripts = TEMPLATES / "skills" / "plan-anchoring" / "scripts"
        for name, dependencies in expected.items():
            with self.subTest(script=name):
                rendered = self.render(scripts / f"{name}.j2", "br")
                match = re.search(r"(?m)^# /// script\n((?:#.*\n)*?)# ///$", rendered)
                self.assertIsNotNone(match, f"{name} must render PEP 723 metadata")
                metadata = tomllib.loads("\n".join(line.removeprefix("# ") for line in match.group(1).splitlines()))
                self.assertEqual(metadata["requires-python"], ">=3.11")
                self.assertEqual(metadata["dependencies"], dependencies)

    def test_decidr_client_consent_command_is_patched_and_fails_closed(self):
        raw = inst.CLIENT_REMOTE_JUDGE_SET + "\n"
        patched = inst.patch_client_remote_judge_command(raw)
        self.assertIsInstance(patched, inst.Ok)
        self.assertEqual(patched.value, inst.CLIENT_REMOTE_JUDGE_SET_UV + "\n")
        missing = inst.patch_client_remote_judge_command("REMOTE_JUDGE_SET = 'changed'\n")
        self.assertIsInstance(missing, inst.Err)
        self.assertEqual(missing.error.code, "RENDER.FAILED")

    def test_cli_render_matches_the_wheel(self):
        """The script tests fall back to the sc-compose CLI where the wheel is missing; both render the same bytes."""
        from layout_support import render_cli
        if shutil.which("sc-compose") is None:
            self.skipTest("the sc-compose CLI is not on PATH (scripts/install_sc_compose_ci.py installs it)")
        with tempfile.TemporaryDirectory() as tmp:
            for template in sorted((TEMPLATES / "skills" / "plan-anchoring" / "scripts").glob("*.py.j2")):
                for tracker in inst.TRACKERS:
                    with self.subTest(script=template.name, tracker=tracker):
                        out = Path(tmp) / tracker / template.name[:-len(".j2")]
                        render_cli(template, tracker, out)
                        self.assertEqual(out.read_text(encoding="utf-8"), self.render(template, tracker))

    def test_installer_settings_match_the_installed_settings_script(self):
        """The installed settings script and installer agree for both tracker configurations."""
        import yaml
        for tracker in inst.TRACKERS:
            template = TEMPLATES / "skills" / "plan-anchoring" / "scripts" / "plan_anchor_settings.py.j2"
            with tempfile.TemporaryDirectory() as tmp:
                for name in ("result", "plan_anchor_paths"):
                    source = TEMPLATES / "skills" / "plan-anchoring" / "scripts" / f"{name}.py.j2"
                    (Path(tmp) / f"{name}.py").write_text(self.render(source, tracker), encoding="utf-8")
                (Path(tmp) / "plan_anchor_settings.py").write_text(self.render(template, tracker), encoding="utf-8")
                code = ("import json, sys\n"
                        f"sys.path.insert(0, {tmp!r})\n"
                        "import yaml, plan_anchor_settings as s\n"
                        "out = {}\n"
                        "for remote in (None, True, False):\n"
                        f"    out[str(remote)] = s.render_settings(s.Settings(1, {tracker!r}, remote))\n"
                        f"out['plan_dir'] = s.render_settings(s.Settings(1, {tracker!r}, True, 'docs/plans/phase-b'))\n"
                        "out['bad'] = sorted(v for v in ('docs/plans/phase-<current>', '../x', '/x', 'x/', 'a\\\\b', 'yes')\n"
                        "                    if s.plan_dir_problem(v))\n"
                        "print(json.dumps(out))\n")
                proc = _run_subprocess([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                installed = json.loads(proc.stdout)
            for remote in (None, True, False):
                with self.subTest(tracker=tracker, remote=remote):
                    text = inst.render_settings(inst.Settings(1, tracker, remote))
                    self.assertEqual(installed[str(remote)], text)
                    parsed = inst.parse_settings(text, yaml)
                    self.assertEqual((parsed.value.anchor_tracker, parsed.value.allow_remote_judge), (tracker, remote))
            with self.subTest(tracker=tracker, plan_dir="docs/plans/phase-b"):
                text = inst.render_settings(inst.Settings(1, tracker, True, "docs/plans/phase-b"))
                self.assertEqual(installed["plan_dir"], text)
                self.assertTrue(text.endswith('plan_dir: "docs/plans/phase-b"\n'))
                self.assertEqual(inst.parse_settings(text, yaml).value.plan_dir, "docs/plans/phase-b")
                self.assertEqual(installed["bad"], sorted(("docs/plans/phase-<current>", "../x", "/x", "x/", "a\\b")))

    def test_runtime_templates_are_copied_verbatim(self):
        """The skill's own templates/*.j2 are sc-compose inputs at run time, not install templates."""
        source = TEMPLATES / "skills" / "plan-anchoring"
        runtime = sorted(t.relative_to(source).as_posix() for t in TEMPLATES.rglob("*.j2") if not inst.is_install_template(t))
        self.assertEqual(runtime, sorted([f"templates/{n}.md.j2" for n in ("agent-invocation", "anchor-tuning-result",
                                                                            "anchor-tuning-review-feedback",
                                                                            "anchor-tuning-testability-request",
                                                                            "anchor-tuning-tune-request")]
                                         + ["templates/change-report.html.j2"]
                                         + [f"templates/{n}-panel.xhtml.j2" for n in ("anchor", "drift", "sprint")]
                                         + ["templates/trace-panel.xhtml.j2", "templates/trace-report.html.j2"]))
        for rel in runtime:
            for tracker in inst.TRACKERS:
                self.assertEqual(self.renderer.skill_file(rel, tracker, "claude").value, (source / rel).read_bytes(), rel)

    def test_br_and_bd_installs_name_one_tracker(self):
        for tracker in inst.TRACKERS:
            for target in inst.TARGETS:
                for rel in self.package.skill:
                    if mixed_by_design(rel):
                        continue
                    text = self.renderer.skill_file(rel, tracker, target).value.decode("utf-8")
                    self.assertEqual(other_tracker_mentions(text, tracker), [], f"{tracker} render of {rel}")
                for name in self.package.agents:
                    text = self.renderer.agent_file(target, name, tracker).value.decode("utf-8")
                    self.assertEqual(other_tracker_mentions(text, tracker), [], f"{tracker} .{target}/agents/{name}")

    def test_both_gates_render_the_selected_tracker(self):
        for tracker in inst.TRACKERS:
            for target in inst.TARGETS:
                for name in ("anchor-plan-review.md", "anchor-sprint-review.md"):
                    with self.subTest(tracker=tracker, target=target, agent=name):
                        text = self.renderer.agent_file(target, name, tracker).value.decode("utf-8")
                        self.assertIn(f"`anchor_tracker` (string, optional): `{tracker}`, as the parent", text)
                        self.assertIn(f"or the resolved tracker is not `{tracker}` (this install is rendered for `{tracker}`", text)
                        self.assertIn('"$ANCHOR_TRACKER" show "$qb" --json', text)
                        self.assertIn('--item-file "$', text)
                        self.assertNotIn("PREREQ.TRACKER", text)

    def test_tracker_command_forms(self):
        br = self.renderer.skill_file("references/bead-layout.md", "br", "claude").value.decode("utf-8")
        bd = self.renderer.skill_file("references/bead-layout.md", "bd", "claude").value.decode("utf-8")
        self.assertIn("br create", br)
        self.assertIn("br update", br)
        self.assertIn("bd create", bd)
        for text in (br, bd):
            self.assertNotIn("bd init", text.replace("never run `bd init`", ""))

    def test_planted_negatives(self):
        self.assertTrue(other_tracker_mentions("run `bd show pa-1`\n", "br"))
        self.assertTrue(other_tracker_mentions("use bd here\n", "br"))
        self.assertTrue(other_tracker_mentions("run br ready\n", "bd"))
        self.assertTrue(other_tracker_mentions("the gate requires bd and a Dolt-backed `.beads/`\n", "br"))
        self.assertTrue(other_tracker_mentions("the item is bd-42\n", "br"))
        self.assertTrue(other_tracker_mentions("the item is br-42\n", "bd"))
        self.assertEqual(other_tracker_mentions("IDs look like ex-42 in scripts/bd_x.py and .beads/\n", "br"), [])
        self.assertFalse(mixed_by_design("scripts/jev_judge.py"))  # scripts are rendered for one tracker too
        self.assertFalse(mixed_by_design("references/jev-api.md"))
        self.assertFalse(mixed_by_design("assets/schemas/anchor-tuning-request.schema.json"))
        # A br render that slipped a bd command in is caught.
        text = self.renderer.skill_file("references/bead-layout.md", "br", "claude").value.decode("utf-8")
        self.assertTrue(other_tracker_mentions(text + "then run `bd ready`\n", "br"))
        # Strict rendering refuses an undeclared variable.
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.md.j2"
            bad.write_text("---\nname: bad\nversion: 1.0.0\nformat: markdown\nrequired_variables:\n  - tracker\n---\n"
                           "{{ tracker }} {{ nope }}\n", encoding="utf-8")
            out = inst.render_template(self.sc, bad, "br", VERSION)
            self.assertIsInstance(out, inst.Err)
            self.assertEqual(out.error.code, "RENDER.FAILED")


# ---------------------------------------------------------------- generated data


class GeneratedDataTests(unittest.TestCase):
    def setUp(self):
        if not _has_commit(gen.BASE):
            self.skipTest(f"history commit {gen.BASE} absent (shallow clone); CI checks out with fetch-depth 0")

    def test_legacy_is_in_sync(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(gen.main(["--check"]), 0, err.getvalue())

    def test_legacy_lacking_history_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "legacy.json"
            data = json.loads(gen.LEGACY.read_text(encoding="utf-8"))
            del data["agents"]["claude"]["anchor-question-tune.md"]
            stale.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            with mock.patch.object(gen, "LEGACY", stale), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(gen.main(["--check"]), 2)  # stale fails CI, and like every CLI here never exits 1

    def test_legacy_covers_retired_files(self):
        legacy = json.loads(gen.LEGACY.read_text(encoding="utf-8"))
        self.assertIn("anchor-question-tune.md", legacy["agents"]["claude"])
        self.assertIn("tests/test_jev_judge.py", legacy["skill"])
        self.assertNotIn("registry.yaml", legacy["agents"]["claude"])
        package = inst.load_package().value
        self.assertNotIn("anchor-question-tune.md", package.agents)
        self.assertFalse([p for p in package.skill if p.startswith("tests/")])


# ---------------------------------------------------------------- harness targets (#81)


class HarnessTargetTests(unittest.TestCase):
    """Target selection and --status need neither sc-compose nor a tracker."""

    def test_status_flags_present_harnesses_with_no_install(self):
        repo = TempRepo(self)
        repo.path(".claude/skills/plan-anchoring").mkdir(parents=True)
        repo.path(".codex").mkdir()
        repo.path(".cursor").mkdir()
        result = inst.status(repo.root)
        self.assertIsInstance(result, inst.Ok, getattr(result, "error", None))
        self.assertEqual(result.value["missing_targets"], ["codex", "cursor"])
        self.assertIn("no plan-anchoring in .codex/, .cursor/", result.value["message"])

    def test_status_reports_nothing_missing_when_every_harness_is_installed(self):
        repo = TempRepo(self)
        repo.path(".claude/skills/plan-anchoring").mkdir(parents=True)
        result = inst.status(repo.root)
        self.assertIsInstance(result, inst.Ok, getattr(result, "error", None))
        self.assertEqual(result.value["missing_targets"], [])
        self.assertNotIn("no plan-anchoring", result.value["message"])

    def test_choose_targets_unions_lock_installs_present_and_requested(self):
        repo = TempRepo(self)
        repo.path(".codex/skills/plan-anchoring").mkdir(parents=True)
        lock = inst.Lock("0.9.2", "br", ("claude",), {})
        self.assertEqual(inst.choose_targets(repo.root, lock, ["cursor"]),
                         {"claude": ["locked"], "codex": ["installed", "present"], "cursor": ["requested"]})

    def test_cli_without_target_requests_nothing(self):
        seen = []
        with mock.patch.object(inst, "install", side_effect=lambda opts, **kw: seen.append(opts) or inst.Ok({})), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(inst.main(["--dest", ".", "--tracker", "br"]), 0)
        self.assertEqual(seen[0].targets, [])


# ---------------------------------------------------------------- install


@needs_wheel
class InstallTests(unittest.TestCase):
    def ok(self, result):
        self.assertIsInstance(result, inst.Ok, getattr(result, "error", None) and result.error.to_json())
        return result.value

    def refused(self, result, code):
        self.assertIsInstance(result, inst.Err, result)
        self.assertEqual(result.error.code, code, result.error.to_json())
        return result.error

    def lock(self, repo):
        return json.loads(repo.path(inst.LOCK_RELPATH).read_text(encoding="utf-8"))

    def tracker_setting(self, repo):
        lines = repo.path(".sc/plan-anchor/settings.yaml").read_text(encoding="utf-8").splitlines()
        return next(line for line in lines if line.startswith("anchor_tracker:"))

    def remote_setting(self, repo):
        lines = repo.path(".sc/plan-anchor/settings.yaml").read_text(encoding="utf-8").splitlines()
        return [line for line in lines if line.startswith("allow_remote_judge:")]

    def assert_installed(self, repo, tracker, targets):
        lock = self.lock(repo)
        self.assertEqual((lock["version"], lock["tracker"], lock["targets"]), (VERSION, tracker, list(targets)))
        for key, digest in lock["files"].items():
            self.assertEqual(sha(repo.path(key).read_bytes()), digest, key)
        package = inst.load_package().value
        for target in targets:
            for rel in package.skill:
                self.assertIn(f".{target}/skills/plan-anchoring/{rel}", lock["files"])
            for name in package.agents:
                self.assertIn(f".{target}/agents/{name}", lock["files"])
        self.assertEqual(self.tracker_setting(repo), f"anchor_tracker: {tracker}")
        layout = repo.path(".claude/skills/plan-anchoring/references/bead-layout.md").read_text(encoding="utf-8")
        self.assertIn(f"{tracker} create", layout)

    def test_fresh_install_br(self):
        repo = TempRepo(self, beads="sqlite")
        data = self.ok(run_install(repo))
        self.assertEqual((data["tracker"], data["tracker_origin"], data["switched"]), ("br", "detected", False))
        self.assert_installed(repo, "br", ["claude"])
        self.assertIn(".claude/", data["commit_paths"])
        self.assertTrue(os.access(repo.path(".claude/skills/plan-anchoring/scripts/jev_judge.py"), os.X_OK)
                        or os.name == "nt")

    def test_fresh_install_bd_all_targets(self):
        repo = TempRepo(self, beads="dolt")
        data = self.ok(run_install(repo, targets=("claude", "codex", "cursor")))
        self.assertEqual(data["tracker"], "bd")
        self.assert_installed(repo, "bd", ["claude", "codex", "cursor"])
        self.assertTrue(repo.path(".cursor/agents/anchor-tuning.md").is_file())
        self.assertFalse(repo.path(".claude/agents/registry.yaml").exists())
        for target in ("claude", "codex", "cursor"):  # the runner contract's registry lives in the skill
            registry = repo.path(f".{target}/skills/plan-anchoring/registry.yaml").read_text(encoding="utf-8")
            self.assertIn(f"path: .{target}/agents/anchor-tuning.md", registry)

    def test_fresh_install_is_not_a_legacy_migration(self):
        repo = TempRepo(self, beads="sqlite")
        data = self.ok(run_install(repo))
        self.assertIsNone(data["previous_version"])
        self.assertFalse(data["migration"])
        self.assertEqual(data["plan"]["replace"], [])
        self.assertEqual(data["plan"]["remove"], [])

    # #81: an upgrade covers every harness the folder uses; --target only adds.
    def test_unlocked_claude_install_upgrades_every_present_harness(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo))
        repo.path(inst.LOCK_RELPATH).unlink()  # an install from before the lock existed
        repo.path(".codex").mkdir()
        repo.path(".cursor").mkdir()
        data = self.ok(run_install(repo, targets=()))
        self.assertEqual(data["targets"], ["claude", "codex", "cursor"])
        self.assertEqual(data["target_reasons"], {"claude": ["installed", "present"], "codex": ["present"],
                                                  "cursor": ["present"]})
        self.assert_installed(repo, "br", ["claude", "codex", "cursor"])

    def test_locked_targets_are_kept(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo, targets=("claude", "codex")))
        data = self.ok(run_install(repo, targets=()))
        self.assertEqual(data["target_reasons"], {"claude": ["locked", "installed", "present"],
                                                  "codex": ["locked", "installed", "present"]})
        self.assert_installed(repo, "br", ["claude", "codex"])

    def test_claude_only_repo_installs_claude_only(self):
        repo = TempRepo(self, beads="sqlite")
        repo.path(".claude").mkdir()
        data = self.ok(run_install(repo, targets=()))
        self.assertEqual(data["target_reasons"], {"claude": ["present"]})
        self.assert_installed(repo, "br", ["claude"])
        self.assertFalse(repo.path(".codex").exists() or repo.path(".cursor").exists())

    def test_no_harness_and_no_target_defaults_to_claude(self):
        repo = TempRepo(self, beads="sqlite")
        data = self.ok(run_install(repo, targets=()))
        self.assertEqual(data["target_reasons"], {"claude": ["default"]})
        self.assert_installed(repo, "br", ["claude"])

    def test_explicit_target_adds_to_the_set(self):
        repo = TempRepo(self, beads="sqlite")
        repo.path(".codex").mkdir()
        data = self.ok(run_install(repo, targets=("cursor",)))
        self.assertEqual(data["target_reasons"], {"codex": ["present"], "cursor": ["requested"]})
        self.assertEqual(self.lock(repo)["targets"], ["codex", "cursor"])

    def test_rerun_is_idempotent(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo))
        before = repo.snapshot()
        data = self.ok(run_install(repo))
        plan = data["plan"]
        self.assertEqual((plan["create"], plan["replace"], plan["remove"], plan["backup"]), ([], [], [], []))
        self.assertIsNone(plan["settings"])
        self.assertEqual(data["commit_paths"], [])
        self.assertEqual(repo.snapshot(), before)

    def test_upgrade_removes_retired_files_and_keeps_others(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo))
        lock = self.lock(repo)
        retired = {".claude/agents/anchor-question-tune.md": b"old agent\n",
                   ".claude/skills/plan-anchoring/tests/test_jev_judge.py": b"old test\n"}
        for key, data in retired.items():
            repo.path(key).parent.mkdir(parents=True, exist_ok=True)
            repo.path(key).write_bytes(data)
            lock["files"][key] = sha(data)
        (repo.path(".claude/skills/plan-anchoring/tests/__pycache__")).mkdir()
        repo.path(".claude/skills/plan-anchoring/tests/__pycache__/x.pyc").write_bytes(b"\0")
        lock["version"] = "0.6.0"
        repo.path(inst.LOCK_RELPATH).write_text(json.dumps(lock), encoding="utf-8")
        repo.path(".claude/agents/mine.md").write_text("consumer agent\n", encoding="utf-8")
        data = self.ok(run_install(repo))
        self.assertEqual(data["previous_version"], "0.6.0")
        self.assertEqual(sorted(data["plan"]["remove"]), sorted(retired))
        for key in retired:
            self.assertFalse(repo.path(key).exists(), key)
        self.assertFalse(repo.path(".claude/skills/plan-anchoring/tests").exists())
        self.assertEqual(repo.path(".claude/agents/mine.md").read_text(encoding="utf-8"), "consumer agent\n")
        self.assertNotIn(".claude/agents/anchor-question-tune.md", self.lock(repo)["files"])

    def test_repo_guidelines_are_never_written_by_the_installer(self):
        key = ".sc/plan-anchor/plan-anchor-repo-guidelines.md"
        repo = TempRepo(self, beads="dolt")
        self.ok(run_install(repo, tracker="bd"))
        self.assertFalse(repo.path(key).exists())  # never created
        data = b"# Owner notes\n\n- Prefer cuts.\r\n\xe2\x80\x94 trailing bytes kept\n"
        repo.path(key).write_bytes(data)
        steps = {
            "rerun": lambda: run_install(repo, tracker="bd"),
            "overwrite": lambda: run_install(repo, tracker="bd", overwrite=True),
            "tracker switch": lambda: (repo.beads("sqlite"), run_install(repo, tracker="br"))[1],
            "add targets": lambda: run_install(repo, tracker="br", targets=("claude", "codex", "cursor")),
        }
        for step, run in steps.items():
            with self.subTest(step=step):
                result = self.ok(run())
                self.assertEqual(repo.path(key).read_bytes(), data)
                plan = result["plan"]
                for kind in ("create", "replace", "remove", "backup"):
                    self.assertNotIn(key, plan[kind])
                self.assertNotIn(key, self.lock(repo)["files"])
        lock = self.lock(repo)  # an upgrade from an earlier version
        lock["version"] = "0.6.0"
        repo.path(inst.LOCK_RELPATH).write_text(json.dumps(lock), encoding="utf-8")
        data_upgrade = self.ok(run_install(repo, tracker="br"))
        self.assertEqual(data_upgrade["previous_version"], "0.6.0")
        self.assertEqual(repo.path(key).read_bytes(), data)
        self.assertNotIn(key, self.lock(repo)["files"])
        repo.path(inst.LOCK_RELPATH).unlink()  # an install from before the lock existed
        self.ok(run_install(repo, tracker="br"))
        self.assertEqual(repo.path(key).read_bytes(), data)
        legacy = json.loads(inst.LEGACY_PATH.read_text(encoding="utf-8"))
        self.assertFalse(any(key in json.dumps(v) for v in legacy.values()))

    def test_modified_file_is_refused_then_backed_up_with_overwrite(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo))
        key = ".claude/agents/anchor-tuning.md"
        repo.path(key).write_text("local edit\n", encoding="utf-8")
        before = repo.snapshot()
        error = self.refused(run_install(repo), "INSTALL.CONFLICT")
        self.assertEqual([(p["code"], p["path"]) for p in error.data["problems"]], [("FILE.MODIFIED", key)])
        self.assertIn(key, error.message)
        self.assertEqual(repo.snapshot(), before)
        data = self.ok(run_install(repo, overwrite=True))
        self.assertEqual(data["plan"]["backup"], [key])
        backups = list(repo.path(".backup").glob(f"*/{key}"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "local edit\n")
        self.assertEqual(sha(repo.path(key).read_bytes()), self.lock(repo)["files"][key])

    def test_modified_retired_file_is_refused(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo))
        lock = self.lock(repo)
        key = ".claude/agents/anchor-question-tune.md"
        lock["files"][key] = sha(b"shipped\n")
        repo.path(inst.LOCK_RELPATH).write_text(json.dumps(lock), encoding="utf-8")
        repo.path(key).write_text("edited\n", encoding="utf-8")
        error = self.refused(run_install(repo), "INSTALL.CONFLICT")
        self.assertEqual(error.data["problems"][0]["code"], "FILE.MODIFIED_RETIRED")
        self.assertTrue(repo.path(key).exists())

    def test_unowned_file_is_never_overwritten(self):
        repo = TempRepo(self, beads="sqlite")
        key = ".claude/agents/anchor-tuning.md"
        repo.path(key).parent.mkdir(parents=True)
        repo.path(key).write_text("someone else's agent\n", encoding="utf-8")
        error = self.refused(run_install(repo), "INSTALL.CONFLICT")
        self.assertEqual([(p["code"], p["path"]) for p in error.data["problems"]], [("FILE.UNOWNED", key)])
        self.assertEqual(sorted(repo.snapshot()), [".beads/metadata.json", key])

    def test_foreign_skill_directory_is_refused(self):
        repo = TempRepo(self, beads="sqlite")
        repo.path(".claude/skills/plan-anchoring").mkdir(parents=True)
        repo.path(".claude/skills/plan-anchoring/SKILL.md").write_text("another skill\n", encoding="utf-8")
        error = self.refused(run_install(repo), "INSTALL.CONFLICT")
        self.assertEqual(error.data["problems"][0]["code"], "SKILL.FOREIGN_DIR")

    def test_switch_br_to_bd_with_dolt(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo, targets=("claude", "codex")))
        repo.beads("dolt")
        error = self.refused(run_install(repo), "TRACKER.MISMATCH")
        self.assertIn("--tracker bd", error.action)
        data = self.ok(run_install(repo, tracker="bd", targets=("claude",)))
        self.assertTrue(data["switched"])
        self.assertEqual((data["previous_tracker"], data["tracker"]), ("br", "bd"))
        self.assertEqual(data["targets"], ["claude", "codex"])  # every locked target is re-rendered
        self.assertEqual(data["plan"]["settings"], {"path": ".sc/plan-anchor/settings.yaml", "from": "br", "to": "bd"})
        self.assertTrue(any("does not migrate issue data" in n for n in data["notes"]))
        self.assert_installed(repo, "bd", ["claude", "codex"])
        sprint = repo.path(".codex/agents/anchor-sprint-review.md").read_text(encoding="utf-8")
        self.assertIn("this install is rendered for `bd`", sprint)

    def test_switch_bd_to_br(self):
        repo = TempRepo(self, beads="dolt")
        self.ok(run_install(repo))
        repo.beads("sqlite")
        data = self.ok(run_install(repo, tracker="br"))
        self.assertTrue(data["switched"])
        self.assert_installed(repo, "br", ["claude"])
        sprint = repo.path(".claude/agents/anchor-sprint-review.md").read_text(encoding="utf-8")
        self.assertIn("this install is rendered for `br`", sprint)

    def test_switch_to_br_without_beads_needs_init_flag(self):
        repo = TempRepo(self, beads="dolt")
        self.ok(run_install(repo))
        repo.beads(None)
        self.refused(run_install(repo, tracker="br"), "TRACKER.NOT_INITIALIZED")
        run = FakeRun()
        self.ok(run_install(repo, tracker="br", init_br=True, run=run))
        self.assertEqual(run.calls, [["/fake/bin/br", "init"]])

    def test_bd_refused_without_dolt(self):
        for backend in ("sqlite", None):
            repo = TempRepo(self, beads=backend)
            result = run_install(repo, tracker="bd", init_br=True)
            error = self.refused(result, "TRACKER.DOLT_REQUIRED")
            self.assertIn("--tracker br", error.action)
            self.assertNotIn("bd init", error.message + error.action)
            self.assertFalse(repo.path(".claude").exists())
            self.assertFalse(repo.path(".beads").exists() and backend is None)

    def test_no_beads_without_init_flag_is_typed_error(self):
        repo = TempRepo(self)
        run = FakeRun()
        error = self.refused(run_install(repo, run=run), "TRACKER.NOT_INITIALIZED")
        self.assertIn("--init-br", error.action)
        self.assertNotIn("bd init", error.message + error.action)
        self.assertEqual(run.calls, [])
        self.assertEqual(repo.snapshot(), {})
        data = self.ok(run_install(repo, init_br=True, run=run))
        self.assertTrue(data["plan"]["br_init"])
        self.assertEqual(run.calls, [["/fake/bin/br", "init"]])
        self.assertIn(".beads/", data["commit_paths"])

    def test_missing_cli_is_typed_error(self):
        repo = TempRepo(self, beads="dolt")
        result = inst.install(inst.Options(dest=repo.root, tracker=None, targets=["claude"]), which=lambda n: None)
        self.refused(result, "TRACKER.CLI_MISSING")

    def test_dry_run_writes_nothing(self):
        repo = TempRepo(self)
        run = FakeRun()
        data = self.ok(run_install(repo, init_br=True, dry_run=True, run=run))
        self.assertTrue(data["dry_run"])
        self.assertTrue(data["plan"]["create"])
        self.assertTrue(data["plan"]["br_init"])
        self.assertEqual(run.calls, [])
        self.assertEqual(repo.snapshot(), {})
        repo2 = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo2))
        repo2.beads("dolt")
        before = repo2.snapshot()
        data = self.ok(run_install(repo2, tracker="bd", dry_run=True))
        self.assertTrue(data["switched"])
        self.assertTrue(data["plan"]["replace"])
        self.assertEqual(repo2.snapshot(), before)

    def test_dest_may_be_a_folder_inside_a_repository(self):
        repo = TempRepo(self, beads="sqlite")
        repo.path("sub").mkdir()
        data = self.ok(inst.install(inst.Options(dest=repo.path("sub"), tracker="br", targets=["claude"]),
                                    which=fake_which, run=FakeRun()))
        self.assertEqual(data["install_root"], str(repo.path("sub")))
        self.assertTrue(repo.path("sub/.claude/skills/plan-anchoring/SKILL.md").is_file())

    def test_dest_must_be_an_existing_directory(self):
        repo = TempRepo(self, beads="sqlite")
        self.refused(inst.install(inst.Options(dest=repo.path("nope"), tracker="br", targets=["claude"]),
                                  which=fake_which), "INSTALL.DEST")

    def test_invalid_lock_is_typed_error(self):
        repo = TempRepo(self, beads="sqlite")
        repo.path(".sc/plan-anchor").mkdir(parents=True)
        repo.path(inst.LOCK_RELPATH).write_text("{not json", encoding="utf-8")
        self.refused(run_install(repo), "INSTALL.LOCK_INVALID")

    def test_missing_sc_compose_is_typed_error(self):
        repo = TempRepo(self, beads="sqlite")
        real = importlib.import_module

        def fake(name, *a, **k):
            if name == "sc_compose":
                raise ImportError("No module named 'sc_compose'")
            return real(name, *a, **k)

        with mock.patch.object(inst.importlib, "import_module", side_effect=fake):
            error = self.refused(run_install(repo), "DEPENDENCY.SC_COMPOSE")
        self.assertIn("uv run", error.action)
        self.assertEqual(repo.snapshot(), {".beads/metadata.json": b'{"backend": "sqlite"}'})

    def test_missing_or_unsupported_sc_decidr_is_typed_error_and_writes_nothing(self):
        self.assertIn(f'#   "{inst.SC_DECIDR_SPEC}",', (PLUGIN / "install.py").read_text(encoding="utf-8"))
        real = inst.metadata.version

        def missing(name):
            if name == "sc-decidr":
                raise inst.metadata.PackageNotFoundError(name)
            return real(name)

        cases = [(missing, "not installed")]
        cases += [(lambda name, found=found: found if name == "sc-decidr" else real(name), found)
                  for found in ("0.4.1", "0.6.0", "0.6.1", "0.6.4", "0.6.6", "0.7.0")]
        for version, message in cases:
            with self.subTest(message=message), mock.patch.object(inst.metadata, "version", side_effect=version):
                repo = TempRepo(self, beads="sqlite")
                error = self.refused(run_install(repo), "DEPENDENCY.SC_DECIDR")
                self.assertIn(message, error.message)
                self.assertIn(inst.SC_DECIDR_SPEC, error.action)
                self.assertEqual(repo.snapshot(), {".beads/metadata.json": b'{"backend": "sqlite"}'})

    def test_the_client_is_the_wheels_template_rendered_for_plan_anchor(self):
        """The bytes the sc-compose CLI renders from the installed wheel, with plan-anchor's name and version."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        variables = {"client_name": "plan-anchor", "sitr": False, "tool_version": VERSION, "sc_decidr_version": inst.metadata.version("sc-decidr")}
        (root / "vars.json").write_text(json.dumps(variables), encoding="utf-8")
        template = inst.client_template()
        _run_subprocess(["sc-compose", "render", "--root", str(template.parent), "--file", str(template), "--strict",
                         "--var-file", str(root / "vars.json"), "--output", str(root / "client.py")], check=True, capture_output=True)
        repo = TempRepo(self, beads="sqlite")
        self.assertIsInstance(run_install(repo), inst.Ok)
        installed = (repo.root / ".claude/skills/plan-anchoring" / inst.CLIENT).read_text(encoding="utf-8")
        raw = (root / "client.py").read_text(encoding="utf-8")
        expected = inst.patch_client_remote_judge_command(raw)
        self.assertIsInstance(expected, inst.Ok)
        self.assertEqual(installed.rstrip("\n"), expected.value.rstrip("\n"))

    def test_cli_envelope_and_exit_codes(self):
        repo = TempRepo(self, beads="sqlite")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = inst.main(["--dest", str(repo.root), "--dry-run"], which=fake_which)
        envelope = json.loads(out.getvalue())
        self.assertEqual((code, envelope["success"], envelope["error"]), (0, True, None))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = inst.main(["--dest", str(repo.root), "--target", "vim"], which=fake_which)
        envelope = json.loads(out.getvalue())
        self.assertEqual((code, envelope["error"]["code"]), (2, "VALIDATION.INPUT"))
        out = io.StringIO()
        with mock.patch.object(inst, "install", side_effect=RuntimeError("boom")), contextlib.redirect_stdout(out):
            code = inst.main(["--dest", str(repo.root)], which=fake_which)
        envelope = json.loads(out.getvalue())
        self.assertEqual((code, envelope["success"], envelope["error"]["code"]), (2, False, "SCRIPT.INTERNAL"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = inst.main(["--dest", str(repo.root), "--tracker", "bd"], which=fake_which)
        self.assertEqual((code, json.loads(out.getvalue())["error"]["code"]), (2, "TRACKER.DOLT_REQUIRED"))

    def test_remote_judge_flags_write_the_setting_and_reruns_keep_it(self):
        repo = TempRepo(self, beads="sqlite")
        data = self.ok(run_install(repo))
        self.assertEqual((data["allow_remote_judge"], data["plan"]["allow_remote_judge"]), (None, None))
        self.assertEqual(self.remote_setting(repo), [])
        self.assertTrue(any("does not set allow_remote_judge" in n for n in data["notes"]))
        data = self.ok(run_install(repo, allow_remote_judge=True))
        self.assertEqual(data["plan"]["allow_remote_judge"],
                         {"path": ".sc/plan-anchor/settings.yaml", "from": None, "to": True})
        self.assertIn(".sc/plan-anchor/settings.yaml", data["commit_paths"])
        self.assertEqual(self.remote_setting(repo), ["allow_remote_judge: true"])
        self.assertEqual(self.tracker_setting(repo), "anchor_tracker: br")
        before = repo.snapshot()
        data = self.ok(run_install(repo))  # no flag: the recorded answer is kept, nothing is rewritten
        self.assertEqual((data["allow_remote_judge"], data["plan"]["allow_remote_judge"], data["commit_paths"]), (True, None, []))
        self.assertEqual(repo.snapshot(), before)
        data = self.ok(run_install(repo, allow_remote_judge=False))
        self.assertEqual(data["plan"]["allow_remote_judge"]["to"], False)
        self.assertEqual(self.remote_setting(repo), ["allow_remote_judge: false"])
        self.ok(run_install(repo, tracker="br"))  # a rerun that rewrites nothing else still keeps it
        self.assertEqual(self.remote_setting(repo), ["allow_remote_judge: false"])

    def test_switching_tracker_keeps_the_remote_judge_answer(self):
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo, allow_remote_judge=True))
        repo.beads("dolt")
        data = self.ok(run_install(repo, tracker="bd"))
        self.assertTrue(data["switched"])
        self.assertEqual((self.tracker_setting(repo), self.remote_setting(repo)),
                         ("anchor_tracker: bd", ["allow_remote_judge: true"]))

    def test_rerun_and_switch_keep_the_plan_dir(self):
        """plan_dir names the current phase folder (docs/plans/phase-<current>); the installer never drops or rewrites it."""
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo, allow_remote_judge=True))
        settings = repo.path(".sc/plan-anchor/settings.yaml")
        settings.write_text(settings.read_text(encoding="utf-8") + "plan_dir: docs/plans/phase-b\n", encoding="utf-8")
        data = self.ok(run_install(repo, allow_remote_judge=False))
        self.assertEqual(data["plan"]["allow_remote_judge"]["to"], False)
        repo.beads("dolt")
        self.ok(run_install(repo, tracker="bd"))
        text = settings.read_text(encoding="utf-8")
        self.assertIn('\nplan_dir: "docs/plans/phase-b"\n', text)
        self.assertEqual((self.tracker_setting(repo), self.remote_setting(repo)), ("anchor_tracker: bd", ["allow_remote_judge: false"]))

    def test_a_placeholder_plan_dir_is_refused(self):
        repo = TempRepo(self, beads="sqlite")
        settings = repo.path(".sc/plan-anchor/settings.yaml")
        settings.parent.mkdir(parents=True)
        settings.write_text("schema_version: 1\nplan_dir: docs/plans/phase-<current>\n", encoding="utf-8")
        self.refused(run_install(repo, tracker="br"), "SETTINGS.INVALID_PLAN_DIR")

    def test_a_hand_written_yaml_yes_reads_as_true_and_writes_back_as_bools(self):
        """Operator decision 2026-10-19: ``yes`` counts as true; the installer only ever writes true or false."""
        repo = TempRepo(self, beads="sqlite")
        self.ok(run_install(repo, allow_remote_judge=True))
        settings = repo.path(".sc/plan-anchor/settings.yaml")
        settings.write_text(settings.read_text(encoding="utf-8").replace("allow_remote_judge: true\n",
                                                                         "allow_remote_judge: yes\n"), encoding="utf-8")
        before = repo.snapshot()
        data = self.ok(run_install(repo, allow_remote_judge=True))  # same answer: nothing to change or rewrite
        self.assertEqual((data["allow_remote_judge"], data["plan"]["allow_remote_judge"], data["commit_paths"]), (True, None, []))
        self.assertEqual(repo.snapshot(), before)
        data = self.ok(run_install(repo, allow_remote_judge=False))
        self.assertEqual(data["plan"]["allow_remote_judge"],
                         {"path": ".sc/plan-anchor/settings.yaml", "from": True, "to": False})
        self.assertEqual(self.remote_setting(repo), ["allow_remote_judge: false"])

    def test_remote_judge_dry_run_writes_nothing(self):
        repo = TempRepo(self, beads="sqlite")
        data = self.ok(run_install(repo, allow_remote_judge=True, dry_run=True))
        self.assertEqual(data["plan"]["allow_remote_judge"]["to"], True)
        self.assertFalse(repo.path(".sc/plan-anchor/settings.yaml").exists())

    def test_remote_judge_cli_flags(self):
        repo = TempRepo(self, beads="sqlite")
        for argv, expected in ((["--allow-remote-judge"], ["allow_remote_judge: true"]),
                               (["--no-remote-judge"], ["allow_remote_judge: false"]),
                               ([], ["allow_remote_judge: false"])):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = inst.main(["--dest", str(repo.root), *argv], which=fake_which, run=FakeRun())
            self.assertEqual(code, 0, out.getvalue())
            self.assertEqual(self.remote_setting(repo), expected)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = inst.main(["--dest", str(repo.root), "--allow-remote-judge", "--no-remote-judge"], which=fake_which)
        self.assertEqual((code, json.loads(out.getvalue())["error"]["code"]), (2, "VALIDATION.INPUT"))
        self.assertEqual(self.remote_setting(repo), ["allow_remote_judge: false"])

    def test_target_dot_form_is_accepted(self):
        self.assertEqual(inst._targets(".claude,codex"), ["claude", "codex"])


# ---------------------------------------------------------------- real installs: purity and switching


def whole_word(name):
    """grep -w: the name with no letter, digit or underscore on either side."""
    return re.compile(rf"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])")


def installed_tree(dest):
    """Every file the installer wrote: the harness folders and .sc/ (the lock and settings), all file types."""
    out = {}
    for top in [f".{t}" for t in inst.TARGETS] + [".sc"]:
        for path in sorted((Path(dest) / top).rglob("*")):
            if path.is_file():
                out[path.relative_to(dest).as_posix()] = path.read_bytes()
    return out


def purity_hits(dest, tracker):
    """Lines in an install that name the other tracker as a whole word, outside the install guide."""
    other = whole_word("bd" if tracker == "br" else "br")
    hits = []
    for rel, data in installed_tree(dest).items():
        if mixed_by_design(rel.split("/skills/plan-anchoring/", 1)[-1]):
            continue
        for number, line in enumerate(data.decode("utf-8").splitlines(), 1):
            if other.search(line):
                hits.append(f"{rel}:{number}:{line}")
    return hits


def _fake_cli(bin_dir, name):
    if os.name == "nt":
        (bin_dir / f"{name}.cmd").write_text("@exit /b 0\r\n", encoding="utf-8")
    else:
        shim = bin_dir / name
        shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        shim.chmod(0o755)


@needs_wheel
class RealInstallTests(unittest.TestCase):
    """install.py run as a process into scratch repositories, every target; the files on disk are checked."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in inst.TRACKERS:
            _fake_cli(self.bin, name)

    def repo(self, name):
        root = self.tmp / name
        root.mkdir()
        _run_subprocess(["git", "init", "-q", str(root)], check=True)
        return root

    def backend(self, root, tracker):
        (root / ".beads").mkdir(exist_ok=True)
        (root / ".beads" / "metadata.json").write_text(
            json.dumps({"backend": "dolt" if tracker == "bd" else "sqlite"}), encoding="utf-8")

    def install(self, root, tracker, plugin=PLUGIN, extra=("--no-remote-judge",)):
        self.backend(root, tracker)
        env = {k: v for k, v in os.environ.items() if k != "TYPESAFE_API_KEY"}
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        proc = _run_subprocess([sys.executable, str(Path(plugin) / "install.py"), "--dest", str(root),
                                "--tracker", tracker, "--target", ",".join(inst.TARGETS), *extra],
                               env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(json.loads(proc.stdout)["success"], proc.stdout)
        return root

    def test_triage_defaults_are_seeded_once_and_never_overwritten(self):
        triage = ".sc/plan-anchor/triage"
        names = {"plan-questions.jsonl", "rules.json", "README.md"}
        for tracker in inst.TRACKERS:
            with self.subTest(tracker=tracker):
                root = self.install(self.repo(f"triage-{tracker}"), tracker)
                folder = root / triage
                self.assertEqual({p.name for p in folder.iterdir()}, names)
                shipped = root / ".claude" / "skills" / "plan-anchoring" / "assets" / "triage"
                for name in names:
                    self.assertEqual((folder / name).read_bytes(), (shipped / name).read_bytes(), name)
                lock = json.loads((root / ".sc" / "plan-anchor" / "install-lock.json").read_text(encoding="utf-8"))
                self.assertFalse(any(k.startswith(triage) for k in lock["files"]))  # the repository owns it
                # the repository edits its rules and drops a file; a rerun changes neither
                (folder / "rules.json").write_text('{"edited": true}\n', encoding="utf-8")
                (folder / "README.md").unlink()
                self.install(root, tracker)
                self.assertEqual((folder / "rules.json").read_text(encoding="utf-8"), '{"edited": true}\n')
                self.assertFalse((folder / "README.md").exists())

    def test_each_install_names_only_its_tracker(self):
        for tracker in inst.TRACKERS:
            with self.subTest(tracker=tracker):
                root = self.install(self.repo(f"fresh-{tracker}"), tracker)
                tree = installed_tree(root)
                self.assertIn(".sc/plan-anchor/install-lock.json", tree)
                self.assertIn(".sc/plan-anchor/settings.yaml", tree)
                for target in inst.TARGETS:
                    self.assertIn(f".{target}/skills/plan-anchoring/scripts/jev_judge.py", tree)
                self.assertEqual(purity_hits(root, tracker), [])
                # The install guide is the one file that names both: it explains the switch.
                guide = tree[".claude/skills/plan-anchoring/references/installation-and-troubleshooting.md"].decode("utf-8")
                self.assertTrue(whole_word("br").search(guide) and whole_word("bd").search(guide))
                grep = shutil.which("grep")
                if grep:  # the same check with the grep a reader would run
                    other = "bd" if tracker == "br" else "br"
                    proc = _run_subprocess([grep, "-rnwI", other, *[f".{t}" for t in inst.TARGETS], ".sc"],
                                           cwd=str(root), capture_output=True, text=True, encoding="utf-8")
                    lines = [line for line in proc.stdout.splitlines()
                             if "references/installation-and-troubleshooting.md:" not in line]
                    self.assertEqual(lines, [])

    def test_every_installed_md_and_py_is_rendered_from_a_template(self):
        skill_src = TEMPLATES / "skills" / "plan-anchoring"
        for tracker in inst.TRACKERS:
            root = self.install(self.repo(f"j2-{tracker}"), tracker)
            checked = 0
            for rel in installed_tree(root):
                if not rel.endswith((".md", ".py")):
                    continue
                with self.subTest(tracker=tracker, path=rel):
                    harness, kind, rest = rel.split("/", 2)
                    if rel.startswith(".sc/plan-anchor/triage/"):  # seeded from the shipped triage asset
                        source = skill_src / "assets" / "triage" / f"{rel.rsplit('/', 1)[1]}.j2"
                    elif kind == "agents":
                        source = TEMPLATES / "agents" / f"{rest}.j2"
                    elif rest.split("/", 1)[1] == inst.CLIENT:
                        source = inst.client_template()
                        self.assertTrue(source.is_file(), source)
                        checked += 1
                        continue
                    else:
                        source = skill_src / f"{rest.split('/', 1)[1]}.j2"
                    if rest in VERBATIM_MD_PY:
                        continue
                    self.assertTrue(source.is_file(), source)
                    self.assertTrue(inst.is_install_template(source), source)
                    checked += 1
            self.assertEqual(checked, 3 * (4 + 5 + 26 + 9 + 1) + 1)  # + the seeded triage README

    def test_switching_trackers_equals_a_fresh_install(self):
        for first, second in (("br", "bd"), ("bd", "br")):
            with self.subTest(switch=f"{first}->{second}"):
                switched = self.install(self.repo(f"switch-{first}-{second}"), first)
                self.install(switched, second, extra=())
                fresh = self.install(self.repo(f"fresh-{second}-for-{first}"), second)
                a, b = installed_tree(switched), installed_tree(fresh)
                self.assertEqual(sorted(a), sorted(b))
                for rel in a:
                    self.assertEqual(a[rel], b[rel], rel)
                    mode = lambda root: os.stat(root / rel).st_mode & 0o777
                    self.assertEqual(mode(switched), mode(fresh), rel)

    def test_planted_tracker_mention_in_a_script_template_is_caught(self):
        plugin = self.tmp / "plugin"
        shutil.copytree(PLUGIN, plugin, ignore=shutil.ignore_patterns("__pycache__"))
        script = plugin / "install" / "templates" / "skills" / "plan-anchoring" / "scripts" / "result.py.j2"
        script.write_text(script.read_text(encoding="utf-8") + "# planted: run bd ready\n", encoding="utf-8")
        root = self.install(self.repo("planted"), "br", plugin=plugin)
        hits = purity_hits(root, "br")
        self.assertEqual(sorted(h.split(":", 1)[0] for h in hits),
                         [f".{t}/skills/plan-anchoring/scripts/result.py" for t in sorted(inst.TARGETS)])
        self.assertTrue(all(h.endswith("# planted: run bd ready") for h in hits), hits)


# ---------------------------------------------------------------- history fixtures


HISTORY = {
    "0.3.0": "7d2d839",   # pre-plugin layout: skills/.claude/...
    "0.4.0": "94c3215",   # ships anchor-question-tune.md and tests/
    "0.4.2": "8b33dd9",   # released from a commit no branch here contains
    "0.6.0": "79dd7a0",
    "0.6.1": "eba5b5a",
}
FIXTURE_LAYOUTS = (
    (re.compile(r"^skills/\.claude/skills/plan-anchoring/(.+)$"), ".claude/skills/plan-anchoring/{}"),
    (re.compile(r"^plugins/sc-plan-anchor/skills/plan-anchoring/(.+)$"), ".claude/skills/plan-anchoring/{}"),
    (re.compile(r"^skills/\.claude/agents/(anchor-[^/]+\.md)$"), ".claude/agents/{}"),
    (re.compile(r"^plugins/sc-plan-anchor/\.claude/agents/(anchor-[^/]+\.md)$"), ".claude/agents/{}"),
)


def vendor_from_history(commit, root):
    """Copy what a consumer vendored at ``commit`` (skill + .claude agents) into ``root``."""
    placed = {}
    for path in _git("ls-tree", "-r", "--name-only", commit).decode().splitlines():
        for pattern, dest in FIXTURE_LAYOUTS:
            m = pattern.match(path)
            if m:
                key = dest.format(m.group(1))
                data = _git("show", f"{commit}:{path}")
                (root / key).parent.mkdir(parents=True, exist_ok=True)
                (root / key).write_bytes(data)
                placed[key] = data
                break
    return placed


@needs_wheel
class HistoryMigrationTests(unittest.TestCase):
    def migrate(self, label):
        commit = HISTORY[label]
        if not _has_commit(commit):
            self.skipTest(f"{label} commit {commit} is not in this clone (it is on no branch; CI cannot fetch it)")
        repo = TempRepo(self, beads="dolt")
        placed = vendor_from_history(commit, repo.root)
        self.assertTrue(placed)
        registry = repo.path(".claude/agents/registry.yaml")
        registry.write_text("consumer: registry\n", encoding="utf-8")
        result = run_install(repo, tracker="bd")
        self.assertIsInstance(result, inst.Ok, getattr(result, "error", None) and result.error.to_json())
        data = result.value
        self.assertTrue(data["migration"])
        lock = json.loads(repo.path(inst.LOCK_RELPATH).read_text(encoding="utf-8"))
        installed = {p.relative_to(repo.root).as_posix() for p in repo.root.rglob("*")
                     if p.is_file() and p.relative_to(repo.root).parts[0] == ".claude"}
        self.assertEqual(installed, set(lock["files"]) | {".claude/agents/registry.yaml"}, label)
        for key in placed:
            if key not in lock["files"]:
                self.assertIn(key, data["plan"]["remove"], key)
        self.assertEqual(data["warnings"], [])
        self.assertEqual(registry.read_text(encoding="utf-8"), "consumer: registry\n")
        rerun = run_install(repo).value
        self.assertEqual((rerun["plan"]["create"], rerun["plan"]["replace"], rerun["plan"]["remove"]), ([], [], []))
        return data

    def test_migrate_0_3_0(self):
        self.migrate("0.3.0")

    def test_migrate_0_4_0_removes_retired_agent_and_tests(self):
        data = self.migrate("0.4.0")
        self.assertIn(".claude/agents/anchor-question-tune.md", data["plan"]["remove"])
        self.assertIn(".claude/skills/plan-anchoring/tests/test_jev_judge.py", data["plan"]["remove"])

    def test_migrate_0_4_2(self):
        data = self.migrate("0.4.2")
        self.assertTrue([k for k in data["plan"]["remove"] if "/tests/" in k])

    def test_migrate_0_6_0_removes_plan_source(self):
        data = self.migrate("0.6.0")
        self.assertTrue(data["plan"]["replace"])
        # ADR-PA-0014: the gates take the caller's sprint text; plan_source.py is no longer shipped.
        self.assertIn(".claude/skills/plan-anchoring/scripts/plan_source.py", data["plan"]["remove"])
        self.assertIn(".claude/skills/plan-anchoring/references/plan-source-contract.md", data["plan"]["remove"])
        self.assertIn(
            ".claude/skills/plan-anchoring/assets/schemas/agent-runner-attestation.schema.json",
            data["plan"]["remove"],
        )

    def test_migrate_0_6_1(self):
        data = self.migrate("0.6.1")
        self.assertIn(".claude/skills/plan-anchoring/scripts/plan_source.py", data["plan"]["remove"])

    def test_edited_legacy_file_is_not_owned(self):
        commit = HISTORY["0.4.0"]
        if not _has_commit(commit):
            self.skipTest(f"0.4.0 commit {commit} is not in this clone")
        repo = TempRepo(self, beads="dolt")
        vendor_from_history(commit, repo.root)
        retired = repo.path(".claude/agents/anchor-question-tune.md")
        retired.write_text(retired.read_text(encoding="utf-8") + "local edit\n", encoding="utf-8")
        edited = repo.path(".claude/agents/anchor-tuning.md")
        edited.write_text(edited.read_text(encoding="utf-8") + "local edit\n", encoding="utf-8")
        result = run_install(repo, tracker="bd")
        self.assertIsInstance(result, inst.Err)
        self.assertEqual([(p["code"], p["path"]) for p in result.error.data["problems"]],
                         [("FILE.UNOWNED", ".claude/agents/anchor-tuning.md")])
        edited.write_text("restored by hand\n", encoding="utf-8")
        data = run_install(repo, tracker="bd", overwrite=True).value
        self.assertIn(".claude/agents/anchor-question-tune.md", data["plan"]["backup"])
        self.assertFalse(retired.exists())


if __name__ == "__main__":
    unittest.main()
