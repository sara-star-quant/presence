"""Maven runs: a green build counts only when surefire or failsafe reported an executed test. Fixtures are real
Maven 3.10.3 output (surefire 3.6.1, JUnit 6.1.3, Java 17), with the project path rewritten."""
from __future__ import annotations

from pathlib import Path

import pytest
from verify import classify_command, run_guards_target

FIXTURES = Path(__file__).parent / "fixtures" / "runners"


def _out(name: str) -> str:
    return (FIXTURES / f"maven-{name}.txt").read_text()


RUNS = [
    ("mvn test", "pass", 0, "test_pass"),
    ("./mvnw test", "pass", 0, "test_pass"),
    ("mvn -B clean test", "pass", 0, "test_pass"),
    ("mvn test -Dtest=AppTest#adds", "subset", 0, "test_pass"),
    ("mvn package", "package", 0, "test_pass"),
    ("mvn verify", "verify-it", 0, "test_pass"),
    ("mvn test", "multi", 0, "test_pass"),
    ("mvn -T 2 test", "multi-t", 0, "test_pass"),
    ("mvn test", "partial-disabled", 0, "test_pass"),
    ("mvn test", "flaky", 0, "test_pass"),
    ("mvn test -Dstyle.color=always", "ansi", 0, "test_pass"),
    ("mvn test", "fail", 1, "test_fail"),
    ("mvn test", "compile-error", 1, "test_fail"),
    ("mvn test -Dtest=NoSuch", "nomatch", 1, "test_fail"),
    ("mvn -q test", "quiet-fail", 1, "test_fail"),
    # exit 0 and BUILD SUCCESS, yet failures were reported: the failure-ignore switch
    ("mvn test -Dmaven.test.failure.ignore=true", "ignore", 0, "test_fail"),
    # exit 0 and BUILD SUCCESS, yet no test ran
    ("mvn test -DskipTests", "skiptests", 0, None),
    ("mvn test -Dmaven.test.skip=true", "mvntestskip", 0, None),
    ("mvn test", "nosrc", 0, None),
    ("mvn test", "disabled", 0, None),
    ("mvn test -Dtest=NoSuch -Dsurefire.failIfNoSpecifiedTests=false", "nomatch-ok", 0, None),
    ("mvn test -pl b", "multi-pl", 0, None),
    ("mvn -q test", "quiet-pass", 0, None),
    # --fail-never exits 0 although a module failed to build
    ("mvn -fn test", "fail-never", 0, "test_fail"),
    ("mvn test --fail-never", "fail-never", 0, "test_fail"),
    ("mvn compile", "compile", 0, "build_pass"),
    # the exit status is the pipe's, so the runner's own summary decides
    ("mvn test | tail -20", "pass", 0, "test_pass"),
    ("mvn test | tail -20", "multi", 0, "test_pass"),
    ("mvn test | tail -20", "fail", 0, "test_fail"),
    ("mvn test | tail -20", "ignore", 0, "test_fail"),
    ("mvn test | tail -20", "fail-never", 0, "test_fail"),
    ("mvn test | tail -20", "skiptests", 0, None),
    ("mvn test | tail -20", "disabled", 0, None),
    ("mvn test | tail -20", "nosrc", 0, None),
]


@pytest.mark.parametrize(("cmd", "fixture", "code", "expected"), RUNS, ids=[f"{r[0]}|{r[1]}" for r in RUNS])
def test_a_maven_run_counts_only_when_a_test_executed(cmd, fixture, code, expected):
    assert classify_command(cmd, code, _out(fixture)) == expected


@pytest.mark.parametrize("cmd", [
    "mvn test", "./mvnw test", "mvn clean install", "mvn verify", "mvn package", "mvn -B -pl a -am test",
    "mvn surefire:test", "mvn org.apache.maven.plugins:maven-surefire-plugin:test", "mvn failsafe:integration-test",
    "mvn -f app/pom.xml test", "mvnd test", "mvn -T 1C -DskipITs verify", "mvn -Dtest=App test", "mvn -D x=y test",
])
def test_a_maven_test_phase_is_a_test_run(cmd):
    assert classify_command(cmd, 0) == "test_pass"
    assert classify_command(cmd, 1) == "test_fail"


@pytest.mark.parametrize("cmd", [
    "mvn -v", "mvn --version", "mvn -h", "mvn --help", "mvn help:effective-pom", "mvn dependency:tree", "mvn clean",
    "echo mvn test", "mvn -f test/pom.xml help:effective-pom", "mvn -pl test help:effective-pom",
    "mvn -P test help:active-profiles", "mvn -s test.xml dependency:tree", "mvn -D test help:help",
    "mvn -rf test help:help", "mvn -l test.log help:help", "mvn --file=test help:help", "mvn -T test help:help",
])
def test_a_maven_run_that_cannot_have_run_tests_is_not_evidence(cmd):
    assert classify_command(cmd, 0) is None


@pytest.mark.parametrize("cmd", [
    "mvn test -DskipTests", "mvn test -D skipTests", "mvn test -Dmaven.test.skip=true", "mvn package -DskipTests=TRUE",
    "mvn test -Dmaven.test.skip.exec", "mvn test -DskipTests=false -DskipTests",
])
def test_a_maven_skip_flag_makes_the_run_no_evidence(cmd):
    assert classify_command(cmd, 0) is None


@pytest.mark.parametrize("cmd", [
    "mvn test -DskipTests=false", "mvn test -Dmaven.test.skip=false", "mvn test -DskipTests -DskipTests=false",
    "mvn test -DskipITs", "mvn test -Dskip=true",
])
def test_a_flag_that_does_not_skip_tests_leaves_the_run_a_test_run(cmd):
    assert classify_command(cmd, 0) == "test_pass"


def test_a_build_that_failed_at_exit_zero_is_a_failure():
    out = (FIXTURES / "maven-fail-never.txt").read_text()
    assert classify_command("mvn compile -fn", 0, out) == "build_fail"
    assert classify_command("mvn compile --fail-never", 0, out) == "build_fail"
    assert classify_command("mvn compile", 0, _out("compile")) == "build_pass"


@pytest.mark.parametrize("cmd", ["mvn test --define=skipTests", "mvn test --define skipTests", "mvn test --define=maven.test.skip=true"])
def test_the_long_define_form_skips_tests_too(cmd):
    assert classify_command(cmd, 0) is None
    assert classify_command("mvn test --define=skipTests=false", 0) == "test_pass"


def test_a_skip_flag_does_not_hide_a_compile():
    assert classify_command("mvn compile -DskipTests", 0) == "build_pass"


def test_a_maven_run_without_output_keeps_the_exit_status_as_before():
    assert classify_command("mvn test", 0, None) == "test_pass"


def test_a_maven_run_that_printed_nothing_is_not_a_pass():
    assert classify_command("mvn test", 0, "") is None
    assert classify_command("mvn -q test", 0, "") is None


def test_a_class_line_alone_is_not_a_summary():
    out = "[INFO] Tests run: 3, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 0.05 s -- in demo.AppTest\n[INFO] BUILD SUCCESS\n"
    assert classify_command("mvn test", 0, out) is None


def test_a_build_success_line_alone_is_not_a_pass():
    assert classify_command("mvn test", 0, "[INFO] BUILD SUCCESS\n") is None


def test_one_module_that_ran_tests_is_enough():
    out = "[INFO] No tests to run.\n[INFO] Tests run: 2, Failures: 0, Errors: 0, Skipped: 0\n[INFO] BUILD SUCCESS\n"
    assert classify_command("mvn test", 0, out) == "test_pass"


def test_a_failure_in_any_module_is_a_failure_even_at_exit_zero():
    out = ("[INFO] Tests run: 2, Failures: 0, Errors: 0, Skipped: 0\n"
           "[ERROR] Tests run: 2, Failures: 0, Errors: 1, Skipped: 0\n[INFO] BUILD SUCCESS\n")
    assert classify_command("mvn test", 0, out) == "test_fail"


def test_only_skipped_tests_ran_nothing():
    out = "[WARNING] Tests run: 4, Failures: 0, Errors: 0, Skipped: 4\n[INFO] BUILD SUCCESS\n"
    assert classify_command("mvn test", 0, out) is None


def test_a_huge_number_in_a_summary_line_cannot_crash_the_check():
    out = "[INFO] Tests run: " + "9" * 5000 + ", Failures: 0, Errors: 0, Skipped: 0\n[INFO] BUILD SUCCESS\n"
    assert classify_command("mvn test", 0, out) is None
    assert classify_command("mvn test | tail", 0, out) is None


def test_a_log_longer_than_the_window_is_not_a_pass():
    # the failure sits before the part of the log that is read
    noise = "[INFO] noise line here\n" * 200000
    out = ("[ERROR] Tests run: 3, Failures: 1, Errors: 0, Skipped: 0\n" + noise
           + "[INFO] Tests run: 3, Failures: 0, Errors: 0, Skipped: 0\n[INFO] BUILD SUCCESS\n")
    assert classify_command("mvn test -Dmaven.test.failure.ignore=true", 0, out) is None
    assert classify_command("mvn test | tail", 0, out) is None


def test_a_hostile_command_line_cannot_make_the_check_slow():
    import time
    for cmd in ("mvn test -D " + "=" * 30000, "mvn " + "-D " * 10000 + "=", "mvn " + ("a:b:" * 7000) + " test"):
        start = time.monotonic()
        classify_command(cmd, 0, "[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n" * 1000)
        assert time.monotonic() - start < 1.0


def test_a_huge_log_is_read_in_linear_time():
    import time
    out = ("[INFO] Running demo.AppTest\n" * 40000) + "[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0\n"
    start = time.monotonic()
    assert classify_command("mvn test", 0, out) == "test_pass"
    assert time.monotonic() - start < 1.0


@pytest.mark.parametrize(("cmd", "guards"), [
    ("mvn test && git commit -m x", True),
    ("./mvnw verify && git commit -m x", True),
    ("mvn compile && git commit -m x", True),
    ("mvn -q test && git commit -m x", True),  # the commit runs only when the tests passed
    ("mvn -v && git commit -m x", False),
    ("mvn -pl test help:effective-pom && git commit -m x", False),
    ("mvn clean && git commit -m x", False),
    # a skip flag leaves nothing that ran tests
    ("mvn test -DskipTests && git commit -m x", False),
    ("mvn test -D skipTests && git commit -m x", False),
    ("mvn test -Dmaven.test.skip=true && git commit -m x", False),
    ("mvn verify -DskipTests=true && git commit -m x", False),
    ("mvn compile -DskipTests && git commit -m x", True),
    ("mvn test -DskipTests=false && git commit -m x", True),
    ("mvn verify -DskipITs && git commit -m x", True),  # unit tests still run
    ("mvn test --define=skipTests && git commit -m x", False),
    ("mvn test --define skipTests=true && git commit -m x", False),
    ("mvn test --define=skipTests=false && git commit -m x", True),
    # an exit status of 0 does not mean the tests passed
    ("mvn -fn test && git commit -m x", False),
    ("mvn test --fail-never && git commit -m x", False),
    ("mvn test -Dmaven.test.failure.ignore=true && git commit -m x", False),
    ("mvn test -Dmaven.test.failure.ignore && git commit -m x", False),
    ("mvn test -D maven.test.failure.ignore=true && git commit -m x", False),
    ("mvn test --define=testFailureIgnore=true && git commit -m x", False),
    ("mvn compile -fn && git commit -m x", False),
    ("mvn test -Dmaven.test.failure.ignore=false && git commit -m x", True),
])
def test_a_maven_run_guards_a_commit_only_when_it_ran_tests(cmd, guards):
    assert run_guards_target(cmd, lambda c: c.startswith("git commit")) is guards
