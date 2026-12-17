import sys

from peqh.execution.process_runner import ProcessRunner


async def test_echo_exit_code():
    runner = ProcessRunner()
    result = await runner.run([sys.executable, "-c", "print('hello-peqh')"], timeout_s=10)
    assert result.exit_code == 0
    assert "hello-peqh" in result.stdout
    assert not result.timed_out
    assert not result.cancelled


async def test_timeout_kills_process():
    runner = ProcessRunner()
    result = await runner.run(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        timeout_s=0.5,
    )
    assert result.timed_out
    assert result.duration_ms < 5000


async def test_shell_metacharacters_are_inert():
    runner = ProcessRunner()
    payload = "; echo INJECTED; rm -rf /"
    result = await runner.run(
        [sys.executable, "-c", "import sys; print(sys.argv[1])", payload],
        timeout_s=10,
    )
    assert result.exit_code == 0
    assert payload in result.stdout
    assert "INJECTED" not in result.stdout.replace(payload, "")
