from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.task.publish import (
    collect_release_task_archives,
    expected_release_archives,
    prepare_release_assets,
    release_build_steps,
    release_manifest,
    release_matrix,
    resolve_release_task,
)
from scripts.tests.workflow_fixtures import require_bash


class PublishTest(unittest.TestCase):
    def test_release_manifest_expands_complete_grouped_matrix(self) -> None:
        manifest = release_manifest()
        archives = expected_release_archives()

        self.assertIn("cjk", manifest)
        self.assertFalse(any(key.startswith("cjk_") for key in manifest))
        self.assertEqual(len(archives), 176)
        self.assertEqual(len(manifest["archives"]), 176)
        self.assertEqual(len(manifest["nf_variants"]), 3)
        self.assertIn("MapleMonoNR-Woff2.zip", archives)
        self.assertIn("MapleMonoSL-Woff2.zip", archives)
        self.assertNotIn("MapleMonoNR-NF-VF.zip", archives)
        self.assertNotIn("MapleMonoSL-NFMono-unhinted.zip", archives)
        self.assertNotIn("MapleMonoNR-NF-CN-VF.zip", archives)
        self.assertIn("MapleMonoNR-NF-CN-unhinted.zip", archives)
        self.assertFalse(
            any("Static" in name or "Variable" in name for name in archives)
        )
        self.assertFalse(any("NFMono-VF" in name for name in archives))
        self.assertFalse(any("NFPropo-VF" in name for name in archives))
        self.assertTrue(
            all(
                name.endswith("-NFMono-unhinted.zip") or "NFMono" not in name
                for name in archives
            )
        )
        self.assertTrue(
            all(
                name.endswith("-NFPropo-unhinted.zip") or "NFPropo" not in name
                for name in archives
            )
        )

    def test_prepare_release_assets_writes_manifest(self) -> None:
        expected = expected_release_archives()
        with tempfile.TemporaryDirectory() as tmp:
            release_dir = Path(tmp)
            for archive_name in expected:
                (release_dir / archive_name).write_bytes(archive_name.encode())

            prepare_release_assets(release_dir)

            self.assertTrue((release_dir / "release-manifest.json").is_file())
            self.assertFalse((release_dir / "SHA256SUMS").exists())
            self.assertFalse(list(release_dir.glob("*.sha256")))

    def test_release_matrix_exposes_twelve_bundle_tasks(self) -> None:
        bundle = release_matrix()["task"]

        self.assertEqual(len(bundle), 12)
        self.assertIn("bundle-default-narrow", bundle)
        self.assertIn("bundle-normal-no-ligature-slim", bundle)

    def test_release_task_uses_full_and_compact_width_plans(self) -> None:
        default_bundle = resolve_release_task("bundle-normal-default")
        default_steps = release_build_steps(default_bundle, ("--least-styles",))
        self.assertEqual(len(default_steps), 8)
        self.assertEqual(len(default_bundle.archive_names()), 22)
        self.assertIn("--nf-variable", default_steps[2].args)
        self.assertIn("--nf-mono", default_steps[3].args)
        self.assertIn("--nf-propo", default_steps[4].args)
        self.assertIn("MapleMonoNormal-NF-JP-VF.zip", default_bundle.archive_names())

        narrow_bundle = resolve_release_task("bundle-normal-narrow")
        narrow_steps = release_build_steps(narrow_bundle, ("--least-styles",))
        self.assertEqual(len(narrow_steps), 4)
        self.assertTrue(all("--least-styles" in step.args for step in narrow_steps))
        self.assertEqual(len(narrow_bundle.archive_names()), 11)
        self.assertIn("--no-nf", narrow_steps[2].args)
        self.assertNotIn("--nf-variable", narrow_steps[2].args)
        self.assertTrue("--cjk" in narrow_steps[3].args)
        self.assertIn("--no-cjk-hinted", narrow_steps[3].args)
        self.assertIn("MapleMonoNormalNR-VF.zip", narrow_bundle.archive_names())
        self.assertIn(
            "MapleMonoNormalNR-NF-KR-unhinted.zip", narrow_bundle.archive_names()
        )
        self.assertNotIn("MapleMonoNormalNR-NF-VF.zip", narrow_bundle.archive_names())
        self.assertNotIn(
            "MapleMonoNormalNR-NFMono-unhinted.zip", narrow_bundle.archive_names()
        )
        self.assertNotIn("MapleMonoNormalNR-NF-JP.zip", narrow_bundle.archive_names())
        self.assertNotIn(
            "MapleMonoNormalNR-NF-JP-VF.zip", narrow_bundle.archive_names()
        )

    def test_collect_release_task_archives_isolates_job_outputs(self) -> None:
        task = resolve_release_task("bundle-default-default")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_dir = root / "archive"
            output_dir = root / "release-task"
            archive_dir.mkdir()
            for archive_name in task.archive_names():
                (archive_dir / archive_name).write_bytes(b"archive")
            (archive_dir / "MapleMono-TTF.zip").write_bytes(b"unrelated")

            collect_release_task_archives(task, archive_dir, output_dir)

            self.assertEqual(
                {path.name for path in output_dir.iterdir()},
                set(task.archive_names()),
            )


class ReleaseTargetValidationTest(unittest.TestCase):
    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        return subprocess.check_output(
            ["git", *args],
            cwd=cwd,
            text=True,
        ).strip()

    def test_validate_release_target_peels_annotated_tag_and_enforces_head_match(
        self,
    ) -> None:
        from scripts.task.publish import (
            resolve_release_commit,
            validate_release_target,
        )

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._git(repo, "init")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "user.email", "test@example.com")

            (repo / "file.txt").write_text("v1\n", encoding="utf-8")
            self._git(repo, "add", "file.txt")
            self._git(repo, "commit", "-m", "v7.9")
            self._git(repo, "tag", "v7.9")

            (repo / "file.txt").write_text("v2\n", encoding="utf-8")
            self._git(repo, "add", "file.txt")
            self._git(repo, "commit", "-m", "v7.10")
            tag_commit = self._git(repo, "rev-parse", "HEAD")
            self._git(repo, "tag", "-a", "v7.10", "-m", "Release v7.10")
            tag_object = self._git(repo, "rev-parse", "refs/tags/v7.10")
            self.assertNotEqual(tag_object, tag_commit)

            # Advance main past the tag to simulate manual workflow_dispatch from main.
            (repo / "file.txt").write_text("main-ahead\n", encoding="utf-8")
            self._git(repo, "add", "file.txt")
            self._git(repo, "commit", "-m", "post-release")

            old_cwd = Path.cwd()
            try:
                os.chdir(repo)
                self.assertEqual(resolve_release_commit("v7.10"), tag_commit)
                with patch("scripts.task.publish.version_tag", return_value="v7.10"):
                    with self.assertRaisesRegex(
                        ValueError, "does not match release tag"
                    ):
                        validate_release_target("v7.10", require_head_match=True)

                    self._git(repo, "checkout", "--detach", tag_commit)
                    prev_tag, resolved_tag, sha = validate_release_target(
                        "v7.10", require_head_match=True
                    )
                    self.assertEqual(
                        (prev_tag, resolved_tag, sha), ("v7.9", "v7.10", tag_commit)
                    )

                with (
                    patch("scripts.task.publish.version_tag", return_value="v8.0"),
                    self.assertRaisesRegex(ValueError, "project version tag"),
                ):
                    validate_release_target("v7.10", require_head_match=True)

                with self.assertRaisesRegex(ValueError, "Unknown release tag"):
                    validate_release_target("v99.0", require_head_match=True)
            finally:
                os.chdir(old_cwd)

    def test_release_workflow_resolves_and_pins_peeled_tag_sha_before_matrix(
        self,
    ) -> None:
        import yaml

        workflow = yaml.safe_load(
            Path(".github/workflows/release.yml").read_text(encoding="utf-8")
        )
        triggers = workflow[True]
        self.assertIn("v*", triggers["push"]["tags"])
        self.assertIn("workflow_dispatch", triggers)

        jobs = workflow["jobs"]
        prepare = jobs["prepare-matrix"]
        self.assertEqual(
            set(prepare["outputs"].keys()),
            {"matrix", "tag", "sha"},
        )
        prepare_steps = prepare["steps"]
        self.assertEqual(prepare_steps[0]["with"]["fetch-depth"], 0)
        resolve_step = next(s for s in prepare_steps if s.get("id") == "resolve")
        self.assertIn("refs/tags/${tag}^{commit}", resolve_step["run"])
        self.assertIn('git checkout --detach "$sha"', resolve_step["run"])

        self.assertLess(
            next(
                i
                for i, s in enumerate(prepare_steps)
                if s.get("name") == "Validate release tag metadata"
            ),
            next(i for i, s in enumerate(prepare_steps) if s.get("id") == "matrix"),
        )

        build_checkout = jobs["build-release"]["steps"][0]
        self.assertEqual(
            build_checkout["with"]["ref"],
            "${{ needs.prepare-matrix.outputs.sha }}",
        )

        create_release = jobs["create-release"]
        self.assertEqual(create_release["needs"], ["prepare-matrix", "build-release"])
        self.assertEqual(
            create_release["steps"][0]["with"]["ref"],
            "${{ github.workflow_sha }}",
        )
        checkout_step = create_release["steps"][1]
        self.assertIn('git checkout --detach "$RELEASE_SHA"', checkout_step["run"])
        release_step = create_release["steps"][-1]
        self.assertEqual(
            release_step["env"]["RELEASE_SHA"],
            "${{ needs.prepare-matrix.outputs.sha }}",
        )
        self.assertEqual(
            release_step["env"]["RELEASE_TAG"],
            "${{ needs.prepare-matrix.outputs.tag }}",
        )

    def test_workflow_validates_checked_out_tag_without_publish_validate(self) -> None:
        import yaml

        bash = require_bash()
        workflow = yaml.safe_load(
            Path(".github/workflows/release.yml").read_text(encoding="utf-8")
        )
        prepare = workflow["jobs"]["prepare-matrix"]["steps"]
        validate = next(
            s["run"]
            for s in prepare
            if s.get("name") == "Validate release tag metadata"
        )
        version_module = Path("scripts/utils/version.py").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._git(repo, "init", "-q")
            self._git(
                repo,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "--allow-empty",
                "-qm",
                "First release",
            )
            self._git(repo, "tag", "v7.9")
            self._git(
                repo,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "--allow-empty",
                "-qm",
                "Next release",
            )
            (repo / "scripts/utils").mkdir(parents=True)
            shutil.copyfile(version_module, repo / "scripts/utils/version.py")
            (repo / "pyproject.toml").write_text(
                '[project]\nversion = "8.0b3"\n', encoding="utf-8"
            )
            # This fixture intentionally has no task.py or validate subcommand.
            command = (
                f'uv() {{ shift 3; {shlex.quote(sys.executable)} "$@"; }}\n{validate}'
            )
            for tag, valid in (
                ("v8.0-beta.3", True),
                ("v8.0-beta3", True),
                ("v8.0-beta.4", False),
            ):
                with self.subTest(tag=tag):
                    result = subprocess.run(
                        [bash, "-e", "-c", command],
                        cwd=repo,
                        env={**os.environ, "RELEASE_TAG": tag},
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(result.returncode == 0, valid, result.stderr)

    def test_workflow_normalizes_legacy_and_unified_release_matrices(self) -> None:
        import yaml

        bash = require_bash()
        workflow = yaml.safe_load(
            Path(".github/workflows/release.yml").read_text(encoding="utf-8")
        )
        steps = workflow["jobs"]["prepare-matrix"]["steps"]
        matrix_step = next(s for s in steps if s.get("id") == "matrix")
        command = (
            f'uv() {{ shift 3; {shlex.quote(sys.executable)} "$@"; }}\n'
            + matrix_step["run"]
        )

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            output = repo / "output"
            env = {
                **os.environ,
                "GITHUB_OUTPUT": str(output),
                "RELEASE_TAG": "v8.0-beta.1",
            }

            def run_matrix(cwd: Path):
                return subprocess.run(
                    [bash, "-e", "-c", command],
                    cwd=cwd,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )

            def read_matrix():
                return json.loads(output.read_text(encoding="utf-8").strip()[7:])

            modern = run_matrix(Path.cwd())
            self.assertEqual(modern.returncode, 0, modern.stderr)
            self.assertEqual(read_matrix(), release_matrix())
            output.unlink()

            (repo / "task.py").write_text(
                """
import argparse
import json
import sys
assert sys.argv[1:3] == ["publish", "matrix"]
parser = argparse.ArgumentParser()
parser.add_argument("kind", choices=("base", "cjk"))
args = parser.parse_args(sys.argv[3:])
name = f"{args.kind}-default-default"
print(json.dumps({"include": [{"task": name}]}))
""",
                encoding="utf-8",
            )
            legacy = run_matrix(repo)
            self.assertEqual(legacy.returncode, 0, legacy.stderr)
            self.assertEqual(
                read_matrix(), {"task": ["base-default-default", "cjk-default-default"]}
            )
            output.unlink()

            (repo / "task.py").write_text('print("not a matrix")\n', encoding="utf-8")
            invalid = run_matrix(repo)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn(
                "Unable to generate the release matrix for v8.0-beta.1", invalid.stderr
            )
            self.assertFalse(output.exists())

    def test_release_guard_uses_live_peeled_tag_and_expands_legacy_archive_glob(
        self,
    ) -> None:
        bash = require_bash()
        guard = Path(".github/scripts/release-gh.sh").resolve()
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "origin"
            repo = Path(tmp) / "checkout"
            remote.mkdir()
            self._git(remote, "init", "-q")
            self._git(remote, "config", "user.name", "Test")
            self._git(remote, "config", "user.email", "test@example.com")
            self._git(remote, "commit", "--allow-empty", "-qm", "Selected release")
            commit = self._git(remote, "rev-parse", "HEAD")
            self._git(remote, "tag", "-a", "v8.0", "-m", "Annotated release")
            self._git(remote, "tag", "v8.1")
            self._git(remote, "clone", "-q", str(remote), str(repo))
            release = repo / "release"
            release.mkdir()
            nested = release / "nested"
            nested.mkdir()
            (release / "old root.zip").touch()
            (nested / "old nested.zip").touch()
            gh = Path(tmp) / "gh"
            gh.write_text(
                '#!/usr/bin/env bash\nprintf "%s\\n" "$@"\n', encoding="utf-8"
            )
            gh.chmod(0o755)

            def invoke(tag: str) -> subprocess.CompletedProcess[str]:
                # Quote the literal glob inside Bash to avoid MSYS startup expansion.
                return subprocess.run(
                    [
                        bash,
                        "-c",
                        '''exec "$BASH" "$0" release create "$1" 'release/*.zip' "${@:2}"''',
                        str(guard),
                        tag,
                        "release/release-manifest.json",
                        "--notes-file",
                        "tagged notes.md",
                        "--draft",
                    ],
                    cwd=repo,
                    env={
                        **os.environ,
                        "RELEASE_TAG": tag,
                        "RELEASE_SHA": commit,
                        "RELEASE_GH": str(gh),
                    },
                    capture_output=True,
                    text=True,
                    check=False,
                )

            for tag in ("v8.0", "v8.1"):
                with self.subTest(tag=tag):
                    result = invoke(tag)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        result.stdout.splitlines(),
                        [
                            "release",
                            "create",
                            "--verify-tag",
                            tag,
                            "release/nested/old nested.zip",
                            "release/old root.zip",
                            "release/release-manifest.json",
                            "--notes-file",
                            "tagged notes.md",
                            "--draft",
                        ],
                    )

            self._git(remote, "commit", "--allow-empty", "-qm", "New commit")
            self._git(remote, "tag", "-f", "-a", "v8.0", "-m", "Moved tag")
            self._git(remote, "tag", "-d", "v8.1")
            for tag in ("v8.0", "v8.1"):
                with self.subTest(tag=tag):
                    self.assertEqual(
                        self._git(repo, "rev-parse", f"{tag}^{{commit}}"), commit
                    )
                    result = invoke(tag)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("no longer points to build commit", result.stderr)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
