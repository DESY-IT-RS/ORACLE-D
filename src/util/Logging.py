# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal infomration please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

import datetime
import logging
import os
import re
import sys

# Verbosity levels
#   low     run lifecycle: parameters, start, end condition, summary (a few per run)
#   medium  events in simulation time: new day, savings-policy switches, job refills
#   high    per-timestep internals, (log_file:) every job start and finish
VALID_VERBOSITY_LEVELS = ("low", "medium", "high")
# TODO: The terminal never shows per-job lines; they go to simulation.log only.

_root_logger = logging.getLogger("CLUSTERSIM")
_sim_logger = logging.getLogger("CLUSTERSIM.Sim")
_job_logger = logging.getLogger("CLUSTERSIM.Job")
_verify_logger = logging.getLogger("CLUSTERSIM.Verify")


def __get_fn_log(log_dir=None):
    if log_dir is not None:
        return os.path.join(log_dir, "simulation.log")

    dir_logs = os.path.join(os.getcwd(), "logs")
    if not os.path.exists(dir_logs):
        os.mkdir(dir_logs)
    tag = f"{datetime.datetime.now():%Y%m%d-%H%M}"
    return os.path.join(dir_logs, f"{tag}.log")


def get_logger():
    """This logger is used for general application-level events."""
    return _root_logger


def get_sim_logger():
    """This logger is used for events during simulation."""
    return _sim_logger


def get_job_logger():
    """This logger is used for job-specific tracking and output."""
    return _job_logger


def get_verify_logger():
    """This logger is used from application start up until verification."""
    return _verify_logger


def setup_initial_logging():
    formatter = logging.Formatter(
        "%(asctime)s  %(levelname)s  [%(filename)s:%(funcName)s]  %(message)s"
    )
    # Clear any existing handlers
    for handler in _verify_logger.handlers[:]:
        handler.close()
        _verify_logger.removeHandler(handler)
    # Initial stream handler
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    _verify_logger.addHandler(stream_handler)
    _verify_logger.setLevel(logging.INFO)
    _verify_logger.propagate = False


def configure_logger(log_dir=None):
    formatter = logging.Formatter(
        "%(asctime)s  %(levelname)s  [%(filename)s:%(funcName)s]  %(message)s"
    )
    # Clear any existing handlers
    for logger in [_root_logger, _sim_logger, _job_logger, _verify_logger]:
        for handler in logger.handlers[:]:
            handler.close()
            logger.removeHandler(handler)
    # Handlers
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    file_handler = logging.FileHandler(__get_fn_log(log_dir))
    file_handler.setFormatter(formatter)
    # RootLogger: File + Stream
    _root_logger.addHandler(stream_handler)
    _root_logger.addHandler(file_handler)
    # SimLogger: propagates to RootLogger
    # JobLogger: File Only, No propagation
    _job_logger.propagate = False
    _job_logger.addHandler(file_handler)
    # VerifyLogger: Stream only, No propagation
    _verify_logger.propagate = False
    _verify_logger.addHandler(stream_handler)


def create_run_directory(config):
    output_cfg = config.setdefault("output", {})
    base_dir = output_cfg.get("log_dir", os.path.join(os.getcwd(), "logs", "runs"))
    os.makedirs(base_dir, exist_ok=True)

    timestamp = f"{datetime.datetime.now():%Y-%m-%d_%H-%M-%S}"
    # Use a descriptive name for run_label for the kind of jobs you are running.
    # For example, "RF20PMTest-50000LHCJobs-Base"
    run_label = output_cfg.get("run_label", _default_run_label(config))
    run_dir = os.path.join(base_dir, f"{timestamp}_{_slugify(run_label)}")

    suffix = 1
    unique_run_dir = run_dir
    while os.path.exists(unique_run_dir):
        suffix += 1
        unique_run_dir = f"{run_dir}_{suffix}"

    os.makedirs(unique_run_dir)
    output_cfg["run_dir"] = unique_run_dir
    return unique_run_dir


def normalize_verbosity(raw_verbosity, default="medium"):
    verbosity = str(raw_verbosity) if raw_verbosity is not None else default
    if verbosity not in VALID_VERBOSITY_LEVELS:
        return default
    return verbosity


def _default_run_label(config):
    initial_jobs = config.get("jobs", {}).get("initial_mix", {})
    total_jobs = sum(initial_jobs.values())
    policy = config.get("Simulation", {}).get("savings_policy", "unknown-policy")
    return f"{total_jobs}jobs_{policy}"


def _slugify(value):
    slug = re.sub(r"[^A-Za-z0-9]+", "_", str(value)).strip("_")
    return slug.lower() or "simulation"


def set_logging_levels(verbosity_raw: str):
    if verbosity_raw == "low":
        _root_logger.setLevel(logging.INFO)
        _sim_logger.setLevel(logging.WARNING)
        _job_logger.setLevel(logging.WARNING)
        _verify_logger.setLevel(logging.ERROR)
        return True
    elif verbosity_raw == "medium":
        _root_logger.setLevel(logging.INFO)
        _sim_logger.setLevel(logging.INFO)
        _job_logger.setLevel(logging.INFO)
        _verify_logger.setLevel(logging.INFO)
        return True
    elif verbosity_raw == "high":
        _root_logger.setLevel(logging.DEBUG)
        _sim_logger.setLevel(logging.DEBUG)
        _job_logger.setLevel(logging.DEBUG)
        _verify_logger.setLevel(logging.DEBUG)
        return True
    else:
        _root_logger.setLevel(logging.INFO)
        _sim_logger.setLevel(logging.INFO)
        _job_logger.setLevel(logging.INFO)
        _verify_logger.setLevel(logging.INFO)
        _verify_logger.warning(
            f"Invalid verbosity: {verbosity_raw}; using default: medium"
        )
        return False
