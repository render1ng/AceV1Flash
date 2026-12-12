"""`uv.lock` stays in step with the extras and platforms `pyproject.toml` declares.

An extra added to `pyproject.toml` without re-running `uv lock` makes every
`uv sync` fail while resolving: uv asks the lock for a dependency the lock never
saw. The same happens when `[tool.uv] environments` admits a platform for which a
dependency publishes no wheel, because universal resolution then has to satisfy
that platform too. Both are checked here without the network.
"""

import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    with (ROOT / name).open("rb") as file:
        return tomllib.load(file)


def normalize(name):
    """PEP 503 normalization, so `mlx_dspark` and `mlx-dspark` are one package."""
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement):
    """`torch>=2.14; sys_platform == 'linux'` -> `torch`."""
    return normalize(re.split(r"[\s<>=!~;\[@]", requirement, maxsplit=1)[0])


class LockedProject(unittest.TestCase):
    def setUp(self):
        self.project = load("pyproject.toml")["project"]
        self.lock = load("uv.lock")
        name = normalize(self.project["name"])
        self.locked = next((package for package in self.lock["package"] if normalize(package["name"]) == name), None)
        self.assertIsNotNone(self.locked, "uv.lock has no entry for this project")
        self.locked_names = {normalize(package["name"]) for package in self.lock["package"]}

    def extras(self):
        return self.project.get("optional-dependencies", {})

    def test_the_lock_knows_every_extra(self):
        """A new extra needs `uv lock`; the lock lists the extras it resolved."""
        self.assertEqual(set(self.locked.get("optional-dependencies", {})), set(self.extras()))
        self.assertEqual(set(self.locked["metadata"]["provides-extras"]), set(self.extras()))

    def test_every_declared_requirement_is_in_the_lock(self):
        declared = {"": list(self.project.get("dependencies", []))}
        declared.update(self.extras())
        for extra, requirements in declared.items():
            listed = (
                self.locked.get("optional-dependencies", {}).get(extra, [])
                if extra
                else self.locked.get("dependencies", [])
            )
            listed_names = {normalize(dependency["name"]) for dependency in listed}
            for requirement in requirements:
                name = requirement_name(requirement)
                with self.subTest(extra=extra or "base", requirement=name):
                    self.assertIn(name, listed_names)
                    self.assertIn(name, self.locked_names)

    def test_the_resolution_covers_only_platforms_with_wheels(self):
        """torch and bitsandbytes publish nothing for s390x or an Intel Mac.

        Admitting such a platform makes universal resolution fail for every
        machine, so the supported markers must exclude it by machine.
        """
        markers = " ".join(self.lock["supported-markers"]).replace('"', "'")
        markers = re.sub(r"\s+", " ", markers)
        self.assertIn("platform_machine == 'arm64' and sys_platform == 'darwin'", markers)
        self.assertIn("platform_machine != 's390x' and sys_platform == 'linux'", markers)
        windows = "platform_machine == 'AMD64' and sys_platform == 'win32'"
        self.assertIn(windows, markers)
        self.assertIn("python_full_version == '3.13.*'", markers)

    def test_a_windows_python_outside_the_lock_is_not_admitted(self):
        """The managed environment is CPython 3.13 (`runtime.rs`), the only locked one."""
        environments = load("pyproject.toml")["tool"]["uv"]["environments"]
        joined = re.sub(r"\s+", " ", " ".join(environments))
        self.assertIn("sys_platform == 'win32'", joined)
        self.assertIn("python_version == '3.13'", joined)
        self.assertNotIn("s390x", joined.replace("platform_machine != 's390x'", ""))


if __name__ == "__main__":
    unittest.main()
