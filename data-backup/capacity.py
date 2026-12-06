"""Filesystem budgets and reserve checks for long-running writes."""
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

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
    with ExitStack() as stack:
        if input_bytes is not None:
            if not paths or kwargs.get('stdin') != subprocess.PIPE:
                raise ValueError('managed byte input requires a watched filesystem and stdin pipe')
            # Retrying communicate() after timeout can leave an unfinished
            # stdin pipe unregistered. An unlinked file supplies stdin
            # without a pipe and stays inside the watched storage budget.
            directory = paths[0][0]
            require(reserve, (directory, len(input_bytes)), *paths[1:])
            stream = stack.enter_context(tempfile.TemporaryFile(dir=directory))
            stream.write(input_bytes)
            stream.seek(0)
            kwargs['stdin'] = stream
        process = stack.enter_context(subprocess.Popen(command, start_new_session=True, **kwargs))
        try:
            while True:
                try:
                    output, error = process.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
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
