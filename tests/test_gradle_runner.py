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
    "gradle testClasses", "echo gradle test", "gradle help --task test", "gradle -p test help", "gradle -b test.gradle tasks",
    "gradle test -q", "gradle test --quiet", "gradle test --warn", "gradle build -xtest", "gradle build --exclude-task=test",
    "gradle test -Dorg.gradle.logging.level=quiet", "gradle -v", "gradle --stop", "gradle --status",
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


def test_a_failed_test_task_is_a_failure_even_when_the_summary_line_says_success():
    out = "> Task :app:test FAILED\n\nBUILD SUCCESSFUL in 2s\n"
    assert classify_command("gradle test | tail", 0, out) == "test_fail"


def test_a_log_with_task_lines_but_no_test_task_is_not_a_pass():
    assert classify_command("gradle test", 0, "> Task :compileJava\n> Task :classes\n\nBUILD SUCCESSFUL in 1s\n") is None


def test_a_hostile_command_line_cannot_make_the_check_slow():
    import time
    for cmd in ("gradle test -x " + "=" * 30000, "gradle " + "-x " * 10000 + "=", "gradle " + ("a:b:" * 7000) + " test"):
        start = time.monotonic()
        classify_command(cmd, 0, "> Task :test\n" * 1000)
        assert time.monotonic() - start < 1.0


def test_a_failing_quiet_run_is_still_a_failure():
    assert classify_command("gradle test -q", 1) == "test_fail"
    assert classify_command("./gradlew test --warn", 1) == "test_fail"


def test_a_gradle_log_without_any_executed_test_task_is_not_a_pass():
    assert classify_command("gradle test", 0, "BUILD SUCCESSFUL in 1s\n") is None


@pytest.mark.parametrize(("cmd", "guards"), [
    ("gradle test && git commit -m x", True),
    ("./gradlew build && git commit -m x", True),
    ("gradle test -m && git commit -m x", False),
    ("gradle build -x test && git commit -m x", False),
    ("gradle -p test help && git commit -m x", False),
    ("gradle test -q && git commit -m x", True),  # the commit runs only when the tests passed
])
def test_a_gradle_run_guards_a_commit_only_when_it_ran_tests(cmd, guards):
    from verify import run_guards_target
    assert run_guards_target(cmd, lambda c: c.startswith("git commit")) is guards
