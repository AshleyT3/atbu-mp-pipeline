# Copyright 2022 Ashley R. Thomas
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
r"""Global logging tests.
"""

from pathlib import Path
import subprocess
import sys

import pytest

# Global logging is set up once per process, so each case runs in its own
# process. Lines are logged by the parent process and by a subprocess, whose
# log records reach the parent through the global logging queue.
_LOGGING_SCRIPT = r'''
import logging
import sys
from concurrent.futures import ProcessPoolExecutor

from atbu.mp_pipeline.mp_global import (
    deinitialize_logging,
    get_process_pool_exec_init_args,
    get_process_pool_exec_init_func,
    global_init,
    initialize_logging,
)

def log_lines(source):
    logging.debug(f"{source}: debug.")
    logging.info(f"{source}: always.")
    logging.info(f"{source}: verbosity 1.", extra={"verbosity": 1})
    logging.info(f"{source}: verbosity 2.", extra={"verbosity": 2})

if __name__ == "__main__":
    logfile, verbosity_level = sys.argv[1], int(sys.argv[2])
    loglevel = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
    console_loglevel = sys.argv[4] if len(sys.argv) > 4 else None
    global_init(logging_level=loglevel or "INFO")
    initialize_logging(
        logfile=logfile,
        loglevel=loglevel,
        verbosity_level=verbosity_level,
        log_console_detail=False,
        console_loglevel=console_loglevel,
    )
    log_lines("parent")
    with ProcessPoolExecutor(
        max_workers=1,
        initializer=get_process_pool_exec_init_func(),
        initargs=get_process_pool_exec_init_args(),
    ) as ppe:
        ppe.submit(log_lines, "subprocess").result()
    deinitialize_logging()
'''


@pytest.mark.parametrize("verbosity_level", [0, 1, 2])
def test_console_verbosity_filter(tmp_path: Path, verbosity_level: int):
    _check_console_verbosity_filter(
        tmp_path=tmp_path,
        verbosity_level=verbosity_level,
        loglevel=None,
        expected_console_verbosity=verbosity_level,
    )


def test_console_verbosity_filter_debug_logging_outputs_all(tmp_path: Path):
    # DEBUG logging is more detailed than any verbosity level of INFO records.
    _check_console_verbosity_filter(
        tmp_path=tmp_path,
        verbosity_level=0,
        loglevel="DEBUG",
        expected_console_verbosity=2,
    )


@pytest.mark.parametrize("verbosity_level", [0, 1, 2])
def test_console_loglevel_separate_from_logfile(
    tmp_path: Path, verbosity_level: int
):
    # DEBUG to the log file does not make the console more detailed.
    _check_console_verbosity_filter(
        tmp_path=tmp_path,
        verbosity_level=verbosity_level,
        loglevel="DEBUG",
        expected_console_verbosity=verbosity_level,
        console_loglevel="INFO",
    )


def _check_console_verbosity_filter(
    tmp_path: Path,
    verbosity_level: int,
    loglevel: str,
    expected_console_verbosity: int,
    console_loglevel: str = None,
):
    script_path = tmp_path / "logging_script.py"
    script_path.write_text(_LOGGING_SCRIPT, encoding="utf-8")
    logfile = tmp_path / "test.log"

    proc = subprocess.run(
        [sys.executable, str(script_path), str(logfile), str(verbosity_level)]
        + ([loglevel or ""] if loglevel or console_loglevel else [])
        + ([console_loglevel] if console_loglevel else []),
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )

    is_debug_console = (console_loglevel or loglevel) == "DEBUG"
    for source in ["parent", "subprocess"]:
        assert (f"{source}: debug." in proc.stdout) == is_debug_console
        assert f"{source}: always." in proc.stdout
        assert (f"{source}: verbosity 1." in proc.stdout) == (
            expected_console_verbosity >= 1
        )
        assert (f"{source}: verbosity 2." in proc.stdout) == (
            expected_console_verbosity >= 2
        )
        # The log file always receives every INFO line.
        logfile_text = logfile.read_text(encoding="utf-8")
        assert f"{source}: always." in logfile_text
        assert f"{source}: verbosity 1." in logfile_text
        assert f"{source}: verbosity 2." in logfile_text
        assert (f"{source}: debug." in logfile_text) == (loglevel == "DEBUG")
