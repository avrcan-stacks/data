"""Filesystem budgets and reserve checks for long-running writes."""
import os
from pathlib import Path
import shutil
import signal
import subprocess

GIB = 1024**3
DEFAULT_RESERVE = 80 * GIB
DEFAULT_MARGIN = GIB


class CapacityError(RuntimeError):
    pass


def configured_reserve():
    value = int(os.environ.get('DATA_BACKUP_LOCAL_RESERVE_BYTES', DEFAULT_RESERVE))
    if value < 0:
        raise ValueError('capacity reserve must be nonnegative')
    return value


def filesystem(path):
    return path.stat().st_dev, os.statvfs(path).f_fsid


def require(reserve, *requirements, margin=DEFAULT_MARGIN):
    """Add simultaneous allocations by filesystem and reserve headroom once."""
    if reserve < 0 or margin < 0:
        raise ValueError('capacity thresholds must be nonnegative')
    filesystems = {}
    for path, size in requirements:
        if size < 0:
            raise ValueError('capacity allocation must be nonnegative')
        path = Path(path)
        key = filesystem(path)
        where, planned = filesystems.get(key, (path, 0))
        filesystems[key] = (where, planned + size)
    for path, planned in filesystems.values():
        if shutil.disk_usage(path).free < reserve + margin + planned:
            raise CapacityError('insufficient storage capacity above configured reserve')


def run(command, watch, *, reserve, input_bytes=None, **kwargs):
    """Stop a writer at the reserve plus margin, then wait for it to exit."""
    paths = [(path, 0) for path in watch]
    require(reserve, *paths)
    with subprocess.Popen(command, start_new_session=True, **kwargs) as process:
        try:
            while True:
                try:
                    output, error = process.communicate(input=input_bytes, timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    input_bytes = None
                    require(reserve, *paths)
            require(reserve, *paths)
        except BaseException:
            if process.poll() is None:
                terminate_group(process)
            raise
    return subprocess.CompletedProcess(command, process.returncode, output, error)


def terminate_group(process):
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
