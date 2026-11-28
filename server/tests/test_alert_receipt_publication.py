"""Real receipt snapshots and the frozen PowerShell publisher share one path."""
import json
import subprocess
import threading
import time
from pathlib import Path

from app.services import alert_observers as observers

HELPER = Path(__file__).resolve().parents[2] / 'deploy/backup-common.ps1'


def writer(tmp_path, count=1):
    script = tmp_path / 'publish.ps1'
    script.write_text("""param($Helper,$Target,$Ready,[int]$Count)
$ErrorActionPreference='Stop'
. $Helper
[IO.File]::WriteAllText($Ready,'ready')
for($i=1;$i -le $Count;$i++){Write-AtomicBackupReceipt @{version=1;sequence=$i} $Target}
""", encoding='utf-8')
    target = tmp_path / 'latest-success-receipt.json'
    target.write_text(json.dumps({'version': 1, 'sequence': 0}), encoding='utf-8')
    ready = tmp_path / 'ready'
    return target, ready, ['pwsh', '-NoProfile', '-File', str(script), str(HELPER), str(target), str(ready), str(count)]


def wait_ready(process, path):
    deadline = time.monotonic() + 10
    while not path.exists() and time.monotonic() < deadline:
        assert process.poll() is None
        time.sleep(.01)
    assert path.exists(), 'Publisher did not reach the owned receipt path'


def test_publication_waits_for_a_brief_foreign_reader(tmp_path):
    target, ready, command = writer(tmp_path)
    process = None
    try:
        with target.open('rb') as reader:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            wait_ready(process, ready)
            time.sleep(.25)
            assert json.load(reader)['sequence'] == 0
        output, _ = process.communicate(timeout=10)
        assert process.returncode == 0, output.decode('utf-8', errors='replace')
        assert observers._read_json(target)['sequence'] == 1
    finally:
        if process and process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_monitor_keeps_old_snapshot_while_publisher_replaces_path(tmp_path):
    target, _, command = writer(tmp_path)
    open_reader = getattr(observers, '_open_receipt', lambda path: path.open('rb'))
    with open_reader(target) as reader:
        result = subprocess.run(command, capture_output=True, timeout=10)
        assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
        assert json.load(reader)['sequence'] == 0
    assert observers._read_json(target)['sequence'] == 1


def test_continuous_monitor_reads_see_complete_receipts(tmp_path):
    target, _, command = writer(tmp_path, count=100)
    open_reader = getattr(observers, '_open_receipt', lambda path: path.open('rb'))
    stopped = threading.Event()
    observations, errors = [], []

    def read():
        while not stopped.is_set():
            try:
                with open_reader(target) as stream:
                    observations.append(json.load(stream)['sequence'])
            except Exception as error:
                errors.append(type(error).__name__)

    thread = threading.Thread(target=read)
    thread.start()
    try:
        result = subprocess.run(command, capture_output=True, timeout=20)
    finally:
        stopped.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')
    assert observations and not errors
    assert observations == sorted(observations)
    assert observers._read_json(target)['sequence'] == 100
