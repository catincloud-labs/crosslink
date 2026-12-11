"""Admit a built wheel and sdist only when they are what an upload should carry.

    python3 .github/release/check-dist.py <dist-directory> \\
        --project <distribution-name> --package <import-name>
    python3 .github/release/check-dist.py --arms

Run by the `build` job in `.github/workflows/publish.yml` on the files an
upload job will upload, before any upload, and by hand the same way. It reads
the files, never `pyproject.toml`, because the build backend assembles the
metadata an index stores.

What it refuses, each named in the error it prints:

  - a directory that does not hold exactly one wheel and one sdist, each
    named for the project and the version the wheel's METADATA carries
  - a METADATA, or an sdist's PKG-INFO, whose `Name` is not the project, that has no
    `License-Expression: Apache-2.0`, no `License-File: LICENSE` or no
    `Development Status :: 3 - Alpha` classifier, that carries a `License ::`
    classifier (PEP 639 excludes one beside an expression), or whose headers
    or the description below them are not ASCII. The description is the
    README, so this is the README read from the file an index will show
  - a `Requires-Dist` that names a URL: a direct reference, which an index
    refuses and which would make an install fetch from somewhere the index
    does not vouch for
  - a wheel with no `conformance` extra that requires pytest, since the
    contract the package ships imports it
  - a wheel that does not hold exactly one METADATA, a wheel without the
    package, its contract or its calibration, or one with a file outside the
    package and its own `.dist-info`
  - an sdist that does not hold exactly one top-level PKG-INFO, or one with
    a file outside the package, `pyproject.toml`, `README.md`
    and `LICENSE`, the list `pyproject.toml` gives the sdist, beside the
    `PKG-INFO` and `.gitignore` the build backend adds
  - a wheel whose `<package>/__init__.py` says a `__version__` other than the
    METADATA's `Version`: the tree writes its version twice, and the tag is
    compared with only one of them (check-version.sh)
  - a file that records what a document used to say (`*.history.md`), in
    either archive
  - an sdist whose PKG-INFO disagrees with the wheel on name or version

Each refusal is one cause in `CAUSES`, which holds the message it prints, and
`judge` and the judge_* functions build every message they print from that
table. A cause is one fixed text: what varies within it is only a value, read
or expected, such as a name, a count, a version or the file it was read from.
A wheel with no single METADATA has no version, so the refusals judged
against the version, the files' names and the sdist's names and version, are
not judged for it; every other is.

Exit codes: 0 admitted; 1 refused, with each cause printed; 64 usage.

`--arms` shows the refusals before the check is trusted: it writes a wheel and
an sdist that pass, then one pair per arm in `ARMS`, each wrong in one way,
and runs this same check on each. An arm is decided by the one cause it
refuses for and by the text it prints, so one refusal cannot stand in for
another, and the pair built right is read last. It holds `ARMS` equal to
`CAUSES` both ways, every cause with an arm and every arm expecting a cause
the table holds, and is red where they differ.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple, NoReturn

ADMITTED = 0
REFUSED = 1
USAGE = 64

VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)

#: What an sdist holds beside the package: the list `pyproject.toml` gives
#: it, and the two files the build backend adds.
SDIST_FILES = ("pyproject.toml", "README.md", "LICENSE", "PKG-INFO", ".gitignore")

#: The lines every METADATA and PKG-INFO must carry, by the cause each one's
#: absence is refused for.
REQUIRED_LINES = {
    "no-licence-expression": "License-Expression: Apache-2.0",
    "no-licence-file": "License-File: LICENSE",
    "no-development-status": "Classifier: Development Status :: 3 - Alpha",
}

#: The wheel's members that must be there, by the cause each one's absence is
#: refused for.
REQUIRED_MEMBERS = {
    "no-package": "{package}/__init__.py",
    "no-contract": "{package}/conformance.py",
    "no-calibration": "{package}/conformance_calibration.py",
}

#: Every cause this check refuses for, with the message it prints. `--arms`
#: holds `ARMS` equal to this table both ways.
CAUSES: dict[str, str] = {
    "not-one-pair": "{directory} holds {files}, expected exactly one wheel and one sdist",
    "misnamed-files": "the files are named {files}, expected {want}",
    "wheel-metadata-count": "{wheel} holds {count} METADATA files",
    "another-name": "{what} names the distribution {name!r}, expected {project!r}",
    **{cause: f"{{what}} has no line {line!r}" for cause, line in REQUIRED_LINES.items()},
    "licence-classifier": "{what} carries {line!r}, which PEP 639 excludes",
    "direct-reference": "{what}: {line!r} names a URL, a direct reference",
    "no-conformance-extra": "{what} has no `conformance` extra that requires pytest",
    "headers-not-ascii": "{what}'s headers are not ASCII",
    "description-not-ascii": "{what}'s description is not ASCII",
    **{cause: f"the wheel has no {member}" for cause, member in REQUIRED_MEMBERS.items()},
    "another-version": "{root} says __version__ {said}, and METADATA says Version {version!r}",
    "history-in-wheel": "the wheel carries {name}, a history file",
    "outside-the-wheel": "the wheel carries {name}, outside the package and its dist-info",
    "sdist-pkg-info-count": "{sdist} holds {count} top-level PKG-INFO files",
    "history-in-sdist": "the sdist carries {name}, a history file",
    "outside-the-sdist": "the sdist carries {name}, outside the list pyproject.toml gives it",
    "sdist-disagrees": "the sdist's PKG-INFO says {name!r} {version!r}, and the wheel says {project!r} {wheel_version!r}",
}


class Refusal(NamedTuple):
    cause: str
    message: str


def refused(cause: str, **read: object) -> Refusal:
    """A refusal for one cause in `CAUSES`, its message built from what was read."""
    return Refusal(cause, CAUSES[cause].format(**read))


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        print(f"check-dist.py: {message}", file=sys.stderr)
        sys.exit(USAGE)


def headers_of(metadata: str) -> list[str]:
    return metadata.replace("\r\n", "\n").split("\n\n", 1)[0].splitlines()


def value_of(headers: list[str], field: str) -> str | None:
    found = [line.split(": ", 1)[1] for line in headers if line.startswith(f"{field}: ")]
    return found[0] if len(found) == 1 else None


def judge_description(whole: str, headers: list[str], what: str) -> list[Refusal]:
    """The text below the headers, judged apart from them so each has its own cause."""
    if "\n".join(headers).isascii() and not whole.isascii():
        return [refused("description-not-ascii", what=what)]
    return []


def judge_metadata(headers: list[str], project: str, what: str = "METADATA") -> list[Refusal]:
    problems = []
    if value_of(headers, "Name") != project:
        problems.append(refused("another-name", what=what, name=value_of(headers, "Name"), project=project))
    problems += [refused(cause, what=what) for cause, line in REQUIRED_LINES.items() if line not in headers]
    problems += [refused("licence-classifier", what=what, line=line) for line in headers if line.startswith("Classifier: License ::")]
    requirements = [line for line in headers if line.startswith("Requires-Dist: ")]
    problems += [refused("direct-reference", what=what, line=line) for line in requirements if "@" in line or "://" in line]
    if "Provides-Extra: conformance" not in headers or not any(
        re.match(r"Requires-Dist: pytest(?![\w.-]).*; extra == .conformance.$", line) for line in requirements
    ):
        problems.append(refused("no-conformance-extra", what=what))
    if not "\n".join(headers).isascii():
        problems.append(refused("headers-not-ascii", what=what))
    return problems


def judge_wheel(wheel: Path, project: str, package: str) -> tuple[list[Refusal], str | None]:
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        metadata = [name for name in names if name.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            return [refused("wheel-metadata-count", wheel=wheel.name, count=len(metadata))], None
        whole = archive.read(metadata[0]).decode("utf-8")
        headers = headers_of(whole)
        root = f"{package}/__init__.py"
        source = archive.read(root).decode("utf-8") if root in names else ""
    for line in headers:
        print(line)
    version = value_of(headers, "Version")
    problems = judge_metadata(headers, project) + judge_description(whole, headers, "METADATA")
    problems += [refused(cause, package=package) for cause, member in REQUIRED_MEMBERS.items() if member.format(package=package) not in names]
    said = VERSION_LINE.findall(source)
    if root in names and said != [version]:
        problems.append(refused("another-version", root=root, said=said, version=version))
    problems += [refused("history-in-wheel", name=name) for name in names if name.endswith(".history.md")]
    own = (f"{package}/", f"{project.replace('-', '_')}-{version}.dist-info/")
    problems += [refused("outside-the-wheel", name=name) for name in names if not name.startswith(own)]
    return problems, version


def judge_sdist(sdist: Path, project: str, package: str, version: str | None, by_version: bool = True) -> list[Refusal]:
    with tarfile.open(sdist) as archive:
        names = archive.getnames()
        info = [name for name in names if name.count("/") == 1 and name.endswith("/PKG-INFO")]
        if len(info) != 1:
            return [refused("sdist-pkg-info-count", sdist=sdist.name, count=len(info))]
        member = archive.extractfile(info[0])
        whole = member.read().decode("utf-8") if member else ""
        headers = headers_of(whole)
    problems = [refused("history-in-sdist", name=name) for name in names if name.endswith(".history.md")]
    root = f"{project.replace('-', '_')}-{version}"
    listed = (f"{root}/src/{package}/", *(f"{root}/{name}" for name in SDIST_FILES))
    problems += [
        refused("outside-the-sdist", name=name)
        for name in names
        if by_version and name != root and not name.startswith(listed[0]) and name not in listed[1:]
        and name not in (f"{root}/src", f"{root}/src/{package}")
    ]
    problems += judge_metadata(headers, project, "PKG-INFO") + judge_description(whole, headers, "PKG-INFO")
    if by_version and (value_of(headers, "Name") != project or value_of(headers, "Version") != version):
        problems.append(refused(
            "sdist-disagrees", name=value_of(headers, "Name"), version=value_of(headers, "Version"),
            project=project, wheel_version=version,
        ))
    return problems


def judge(directory: Path, project: str, package: str) -> list[Refusal]:
    files = sorted(path.name for path in directory.iterdir()) if directory.is_dir() else []
    wheels = [name for name in files if name.endswith(".whl")]
    sdists = [name for name in files if name.endswith(".tar.gz")]
    if len(wheels) != 1 or len(sdists) != 1 or len(files) != 2:
        return [refused("not-one-pair", directory=directory, files=files)]
    problems, version = judge_wheel(directory / wheels[0], project, package)
    # Without one METADATA in the wheel there is no version, so what is judged
    # against the version is not judged. A METADATA that carries no Version is
    # still judged against it: no cause names a missing Version, and these are
    # what refuse it.
    by_version = not any(problem.cause == "wheel-metadata-count" for problem in problems)
    stem = project.replace("-", "_")
    want = sorted([f"{stem}-{version}-py3-none-any.whl", f"{stem}-{version}.tar.gz"])
    if by_version and files != want:
        problems.append(refused("misnamed-files", files=files, want=want))
    return problems + judge_sdist(directory / sdists[0], project, package, version, by_version)


# --- the arms ---------------------------------------------------------------

PROJECT = "catincloud-example"
PACKAGE = "example"
GOOD_METADATA = (
    "Metadata-Version: 2.4\n"
    "Name: catincloud-example\n"
    "Version: 1.2.3\n"
    "License-Expression: Apache-2.0\n"
    "License-File: LICENSE\n"
    "Classifier: Development Status :: 3 - Alpha\n"
    "Requires-Dist: pyyaml>=6.0\n"
    "Provides-Extra: conformance\n"
    "Requires-Dist: pytest>=8.4; extra == 'conformance'\n"
    "\n"
    "The description, which may say anything: name @ https://example.invalid\n"
)
GOOD_MEMBERS = {
    "example/__init__.py": '__version__ = "1.2.3"\n',
    "example/conformance.py": "",
    "example/conformance_calibration.py": "",
}


def write_pair(
    directory: Path,
    metadata: str | None = GOOD_METADATA,
    members: dict[str, str] | None = None,
    pkg_info: str | None = None,
    sdist_extra: str | None = None,
    wheel_name: str = "catincloud_example-1.2.3-py3-none-any.whl",
    pkg_info_at: str = "catincloud_example-1.2.3/PKG-INFO",
) -> None:
    """A wheel and an sdist, built right but for what the arguments change.

    `metadata=None` writes the wheel with no METADATA.
    """
    directory.mkdir(parents=True)
    members = GOOD_MEMBERS if members is None else members
    with zipfile.ZipFile(directory / wheel_name, "w") as wheel:
        for name, text in members.items():
            wheel.writestr(name, text)
        if metadata is not None:
            wheel.writestr("catincloud_example-1.2.3.dist-info/METADATA", metadata)
    with tarfile.open(directory / "catincloud_example-1.2.3.tar.gz", "w:gz") as sdist:
        entries = {pkg_info_at: GOOD_METADATA if pkg_info is None else pkg_info}
        if sdist_extra:
            entries[f"catincloud_example-1.2.3/{sdist_extra}"] = "old text\n"
        for name, text in entries.items():
            data = text.encode("utf-8")
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            sdist.addfile(entry, io.BytesIO(data))


def changed(old: str, new: str) -> str:
    assert old in GOOD_METADATA, old
    return GOOD_METADATA.replace(old, new)


def without(member: str) -> dict[str, str]:
    return {name: text for name, text in GOOD_MEMBERS.items() if name != member}


class Arm(NamedTuple):
    name: str
    #: The one cause in `CAUSES` the pair must be refused for.
    cause: str
    #: Text the refusal must print, so an arm aimed at one instance of a cause
    #: (one file, one line) is not met by another.
    says: str
    write: Callable[[Path], None]


ARMS: tuple[Arm, ...] = (
    Arm("another distribution name", "another-name", "METADATA names the distribution 'example'",
        lambda d: write_pair(d, changed("Name: catincloud-example", "Name: example"))),
    Arm("no licence expression", "no-licence-expression", "no line 'License-Expression: Apache-2.0'",
        lambda d: write_pair(d, changed("License-Expression: Apache-2.0\n", ""))),
    Arm("no licence file", "no-licence-file", "no line 'License-File: LICENSE'",
        lambda d: write_pair(d, changed("License-File: LICENSE\n", ""))),
    Arm("a licence classifier", "licence-classifier", "which PEP 639 excludes",
        lambda d: write_pair(d, changed("Classifier: Dev", "Classifier: License :: OSI Approved\nClassifier: Dev"))),
    Arm("no development status", "no-development-status", "no line 'Classifier: Development Status :: 3 - Alpha'",
        lambda d: write_pair(d, changed("3 - Alpha", "4 - Beta"))),
    Arm("a requirement on a git URL", "direct-reference", "METADATA: 'Requires-Dist: other @ git",
        lambda d: write_pair(d, changed("Requires-Dist: pyyaml>=6.0", "Requires-Dist: other @ git+https://example.invalid/other@abc"))),
    Arm("an extra on a git URL", "direct-reference", "METADATA: \"Requires-Dist: other@ git",
        lambda d: write_pair(d, GOOD_METADATA.replace("\n\n", "\nRequires-Dist: other@ git+https://example.invalid/o ; extra == 'service'\n\n", 1))),
    Arm("no conformance extra", "no-conformance-extra", "no `conformance` extra that requires pytest",
        lambda d: write_pair(d, changed("Provides-Extra: conformance\nRequires-Dist: pytest>=8.4; extra == 'conformance'\n", ""))),
    Arm("pytest under another extra", "no-conformance-extra", "no `conformance` extra that requires pytest",
        lambda d: write_pair(d, changed("extra == 'conformance'", "extra == 'test'"))),
    Arm("a header that is not ASCII", "headers-not-ascii", "headers are not ASCII",
        lambda d: write_pair(d, changed("Requires-Dist: pyyaml>=6.0", "Summary: caf" + chr(233) + "\nRequires-Dist: pyyaml>=6.0"))),
    Arm("a description that is not ASCII", "description-not-ascii", "METADATA's description is not ASCII",
        lambda d: write_pair(d, changed("The description, which", "The description, caf" + chr(233) + ", which"))),
    Arm("a description that is not ASCII in the sdist alone", "description-not-ascii", "PKG-INFO's description is not ASCII",
        lambda d: write_pair(d, pkg_info=changed("The description, which", "The description, caf" + chr(233) + ", which"))),
    Arm("no package in the wheel", "no-package", "the wheel has no example/__init__.py",
        lambda d: write_pair(d, members=without("example/__init__.py"))),
    Arm("no contract in the wheel", "no-contract", "the wheel has no example/conformance.py",
        lambda d: write_pair(d, members=without("example/conformance.py"))),
    Arm("no calibration in the wheel", "no-calibration", "the wheel has no example/conformance_calibration.py",
        lambda d: write_pair(d, members=without("example/conformance_calibration.py"))),
    Arm("the package says another version", "another-version", "says __version__ ['1.2.4']",
        lambda d: write_pair(d, members={**GOOD_MEMBERS, "example/__init__.py": '__version__ = "1.2.4"\n'})),
    Arm("the package says no version", "another-version", "says __version__ []",
        lambda d: write_pair(d, members={**GOOD_MEMBERS, "example/__init__.py": ""})),
    Arm("a history file in the wheel", "history-in-wheel", "the wheel carries example/NOTES.history.md",
        lambda d: write_pair(d, members={**GOOD_MEMBERS, "example/NOTES.history.md": "old\n"})),
    Arm("a history file in the sdist", "history-in-sdist", "the sdist carries catincloud_example-1.2.3/src/example/NOTES.history.md, a history file",
        lambda d: write_pair(d, sdist_extra="src/example/NOTES.history.md")),
    Arm("a file the sdist is not given", "outside-the-sdist", "the sdist carries catincloud_example-1.2.3/AGENTS.md, outside the list",
        lambda d: write_pair(d, sdist_extra="AGENTS.md")),
    Arm("a second package in the wheel", "outside-the-wheel", "the wheel carries other/__init__.py, outside the package",
        lambda d: write_pair(d, members={**GOOD_MEMBERS, "other/__init__.py": ""})),
    Arm("a plugin of pytest, not pytest", "no-conformance-extra", "no `conformance` extra that requires pytest",
        lambda d: write_pair(d, changed("Requires-Dist: pytest>=8.4; extra", "Requires-Dist: pytest-cov>=8.4; extra"))),
    Arm("a git URL in the sdist alone", "direct-reference", "PKG-INFO: 'Requires-Dist: other @ git+https://example.invalid/other@abc' names a URL",
        lambda d: write_pair(d, pkg_info=changed("Requires-Dist: pyyaml>=6.0", "Requires-Dist: other @ git+https://example.invalid/other@abc"))),
    Arm("a header that is not ASCII in the sdist alone", "headers-not-ascii", "PKG-INFO's headers are not ASCII",
        lambda d: write_pair(d, pkg_info=changed("Requires-Dist: pyyaml>=6.0", "Summary: caf" + chr(233) + "\nRequires-Dist: pyyaml>=6.0"))),
    Arm("an sdist for another version", "sdist-disagrees", "the sdist's PKG-INFO says 'catincloud-example' '1.2.4'",
        lambda d: write_pair(d, pkg_info=GOOD_METADATA.replace("Version: 1.2.3", "Version: 1.2.4"))),
    Arm("a wheel named for another version", "misnamed-files", "the files are named",
        lambda d: write_pair(d, wheel_name="catincloud_example-1.2.4-py3-none-any.whl")),
    Arm("no METADATA in the wheel", "wheel-metadata-count", "catincloud_example-1.2.3-py3-none-any.whl holds 0 METADATA files",
        lambda d: write_pair(d, metadata=None)),
    Arm("no top-level PKG-INFO in the sdist", "sdist-pkg-info-count", "catincloud_example-1.2.3.tar.gz holds 0 top-level PKG-INFO files",
        lambda d: write_pair(d, pkg_info_at="catincloud_example-1.2.3/src/PKG-INFO")),
    Arm("a third file", "not-one-pair", "expected exactly one wheel and one sdist",
        lambda d: (write_pair(d), (d / "notes.txt").write_text("x", encoding="utf-8"))[0]),
    Arm("no files", "not-one-pair", "expected exactly one wheel and one sdist", lambda d: d.mkdir(parents=True)),
)


def unmatched() -> list[str]:
    """`ARMS` against `CAUSES`, both ways: a cause no arm shows refusing, and an arm whose cause the table does not hold."""
    armed = {arm.cause for arm in ARMS}
    return [f"the cause {cause!r} has no arm in ARMS" for cause in CAUSES if cause not in armed] + [
        f"the arm {arm.name!r} expects the cause {arm.cause!r}, which CAUSES does not hold" for arm in ARMS if arm.cause not in CAUSES
    ]


def run_arms() -> int:
    red = 0
    for problem in unmatched():
        print(f"::error::{problem}")
        red += 1
    print(f"{'ok  ' if red == 0 else 'RED '} every cause in CAUSES has an arm, and every arm expects one of them")
    with tempfile.TemporaryDirectory() as temp:
        for index, arm in enumerate(ARMS):
            directory = Path(temp) / f"arm-{index:02d}"
            arm.write(directory)
            print(f"::group::{arm.name}", flush=True)
            problems = judge(directory, PROJECT, PACKAGE)
            for problem in problems:
                print(f"{problem.cause}: {problem.message}")
            print("::endgroup::", flush=True)
            # Exactly one cause, and the one built: an arm wrong in two ways
            # shows only that one of them is caught.
            as_built = len(problems) == 1 and problems[0].cause == arm.cause and arm.says in problems[0].message
            print(f"{'ok  ' if as_built else 'RED '} refused: {arm.name}")
            if not as_built:
                print(f"::error::{arm.name}: expected the one cause {arm.cause!r}, saying {arm.says!r}, got {problems}")
                red += 1
        admitted = Path(temp) / "admitted"
        write_pair(admitted)
        problems = judge(admitted, PROJECT, PACKAGE)
        print(f"{'ok  ' if not problems else 'RED '} admitted: the pair built right")
        if problems:
            print(f"::error::the pair built right was refused: {problems}")
            red += 1
    return ADMITTED if red == 0 else REFUSED


def main(argv: list[str] | None = None) -> int:
    parser = Parser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--project")
    parser.add_argument("--package")
    parser.add_argument("--arms", action="store_true")
    args = parser.parse_args(argv)
    if args.arms:
        if args.directory or args.project or args.package:
            parser.error("--arms takes no other argument")
        return run_arms()
    if not (args.directory and args.project and args.package):
        parser.error("a directory, --project and --package are required")
    problems = judge(args.directory, args.project, args.package)
    for problem in problems:
        print(f"::error::{problem.message}")
    print("admitted" if not problems else "refused")
    return ADMITTED if not problems else REFUSED


if __name__ == "__main__":
    sys.exit(main())
