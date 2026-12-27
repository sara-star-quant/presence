"""Gradle runs: a green build counts only when a test task executed. Fixtures are real Gradle 9.9.4 output
(Java 21, JUnit 5), with the project path rewritten."""
from __future__ import annotations

from pathlib import Path

import pytest
from verify import classify_command

FIXTURES = Path(__file__).parent / "fixtures" / "runners"


def _out(name: str) -> str:
    return (FIXTURES / f"gradle-{name}.txt").read_text()


RUNS = [
    ("gradle test", "pass", 0, "test_pass"),
    ("./gradlew test", "pass", 0, "test_pass"),
    ("gradle test --rerun-tasks", "rerun", 0, "test_pass"),
    ("gradle test --tests CalcTest.adds", "subset", 0, "test_pass"),
    ("gradle test", "fail", 1, "test_fail"),
    ("gradle test --tests NoSuchTest", "nomatch", 1, "test_fail"),
    # exit 0 and BUILD SUCCESSFUL, yet no test ran: reused result, or no test sources
    ("gradle test", "uptodate", 0, None),
    ("./gradlew test", "nosource", 0, None),
    ("gradle test | tail -20", "pass", 0, "test_pass"),
    ("gradle test | tail -20", "uptodate", 0, None),
    ("gradle test | tail -20", "nosource", 0, None),
    ("gradle test | tail -20", "fail", 0, "test_fail"),
]


@pytest.mark.parametrize(("cmd", "fixture", "code", "expected"), RUNS, ids=[f"{r[0]}|{r[1]}" for r in RUNS])
def test_a_gradle_run_counts_only_when_a_test_task_executed(cmd, fixture, code, expected):
    assert classify_command(cmd, code, _out(fixture)) == expected


@pytest.mark.parametrize("cmd", [
    "gradle test", "./gradlew test", "gradle check", "./gradlew :app:test", "./gradlew :app:testDebugUnitTest",
    "gradle jvmTest", "gradle allTests", "gradle integrationTest", "gradle clean test", "gradle --no-daemon test",
])
def test_a_gradle_test_task_is_a_test_run(cmd):
    assert classify_command(cmd, 0) == "test_pass"
    assert classify_command(cmd, 1) == "test_fail"


@pytest.mark.parametrize("cmd", [
    "gradle build -x test", "gradle build --exclude-task test", "gradle check -x :app:test", "gradle test --dry-run",
    "gradle test -m", "gradle tasks", "gradle clean", "gradle --version", "gradle dependencies", "gradle compileJava",
    "gradle testClasses", "echo gradle test",
])
def test_a_gradle_run_that_cannot_have_run_tests_is_not_evidence(cmd):
    assert classify_command(cmd, 0) is None


def test_a_gradle_build_is_build_evidence():
    assert classify_command("gradle build", 0) == "build_pass"
    assert classify_command("./gradlew build", 1) == "build_fail"


def test_one_executed_test_task_in_a_multi_module_build_is_enough():
    out = "> Task :lib:test UP-TO-DATE\n> Task :app:test\n\nBUILD SUCCESSFUL in 3s\n"
    assert classify_command("gradle test", 0, out) == "test_pass"


def test_every_test_task_reused_or_without_sources_is_nothing_ran():
    out = "> Task :lib:test FROM-CACHE\n> Task :app:test NO-SOURCE\n\nBUILD SUCCESSFUL in 1s\n"
    assert classify_command("gradle test", 0, out) is None


def test_a_compile_task_with_test_in_its_name_is_not_a_test_task():
    out = "> Task :compileTestJava UP-TO-DATE\n> Task :testClasses UP-TO-DATE\n> Task :test\n\nBUILD SUCCESSFUL in 1s\n"
    assert classify_command("gradle test", 0, out) == "test_pass"
