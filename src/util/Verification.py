# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

"""Start-up verification of the configuration and the input data files.

``verify_config`` collects every problem that would otherwise make a run hang,
crash part-way, or silently produce wrong numbers. The simulation only starts
when no errors were found, and it uses the inventory and carbon data loaded
here, so the checked data is the data that is simulated.
"""

from __future__ import annotations

import csv
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

from cluster.Cluster import CarbonRecord
from cluster.ClusterLoader import load_cluster_directory, load_cluster_inventory
from cluster.WorkerNode import WorkerNode
from jobs.Jobs import Job
from jobs.VOJobFactory import (
    ATLASJobFactory,
    GridPPJobFactory,
    LHCbJobFactory,
    VOJobFactory,
)
from simulation.Time import SimulationTime
from util import Logging

logger = Logging.get_logger()
verify_logger = Logging.get_verify_logger()
START_TIME_FORMAT = "%Y-%m-%d %H:%M"
CARBON_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"
# Rows are half-hourly segments; finer data (e.g. 15 min) is fine, coarser data is not.
MAX_CARBON_ROW_SPACING = timedelta(minutes=30)

REQUIRED_KEYS = {
    "simulation": (
        "desired_starttime",
        "simulation_length",
        "timestep",
        "savings_policy",
    ),
    "carbon_intensity": ("folder", "filename", "high_CI_threshold"),
    # Plus either inventory_csv and frequency_csv, or inventory_dir: see _check_cluster.
    "cluster": ("cluster_name", "strict"),
    "jobs": ("initial_mix", "regular_incoming_mix"),
}

VALID_SAVINGS_POLICIES = (
    "none",
    "cd",
    "cdcd",
    "cd1721",
    "cdcd1721",
    "middaymaxcd",
    "highforecast",
)

# Largest job each VO factory can create: (cores, GB per core).
# The core counts mirror the __require_cores methods in jobs/VOJobFactory.py.
LARGEST_JOB_BY_VO = {
    "ATLAS": (8, ATLASJobFactory("")._memory_required_GB_per_core),
    "LHCb": (8, LHCbJobFactory("")._memory_required_GB_per_core),
    "GridPP": (1, GridPPJobFactory("")._memory_required_GB_per_core),
}
LARGEST_GENERIC_JOB = (8, VOJobFactory("")._memory_required_GB_per_core)


@dataclass
class VerificationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    # Filled in when the corresponding checks pass.
    savings_policy: str = field(default="none")
    # Initial value provided for static analysis
    start_time: datetime = datetime(2024, 1, 1, 0, 0, 0)
    end_time: datetime = datetime(2024, 1, 1, 0, 0, 0)
    timestep: int = 600  # 10 minutes
    inventory: dict[str, int] = field(default_factory=dict)
    worker_nodes: list[WorkerNode] = field(default_factory=list)
    carbon_data: list[CarbonRecord] = field(default_factory=list)

    @property
    def ok(self):
        return not self.errors

    def fail(self, message):
        verify_logger.error(f"FAILED:\t {message}")
        self.errors.append(message)

    def warn(self, message):
        verify_logger.warning(f"WARNING:\t {message}")
        self.warnings.append(message)

    def succeed(self, message):
        verify_logger.debug(f"OK:\t {message}")
        self.passed.append(message)


def _is_count(value, minimum):
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def _parse_float(raw: str) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def last_update_time(
    start: datetime, simulation_length: int, timestep: int
) -> datetime:
    """Time of the last Cluster.update(): the loop stops after the first update at or past the end."""
    steps = math.ceil(simulation_length / timestep)
    return start + timedelta(seconds=steps * timestep)


def find_carbon_data_year(config) -> int | None:
    filename = config.get("filename", "")
    match = re.findall(r"\d{4}", filename)
    if match:
        return int(match[0])
    return None


def verify_config(config):
    """Check the config and its input files; return all problems and the loaded data."""
    result = VerificationResult()

    missing = [
        f"{section}.{key}"
        for section, keys in REQUIRED_KEYS.items()
        for key in keys
        if not isinstance(config.get(section), dict) or key not in config[section]
    ]
    if missing:
        result.fail(f"Missing config entries: {', '.join(missing)}.")
        return result
    result.succeed("All required config entries are present.")

    carbon_data_year = find_carbon_data_year(config["carbon_intensity"])
    _check_simulation(config["simulation"], carbon_data_year, result)
    _check_jobs(config["jobs"], result)
    _check_cluster(config["cluster"], config["jobs"], result)
    _check_carbon_data(config["carbon_intensity"], result)

    threshold = config["carbon_intensity"]["high_CI_threshold"]
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        result.fail(
            f"carbon_intensity.high_CI_threshold must be a number, got {threshold!r}."
        )
    else:
        result.succeed(f"carbon_intensity.high_CI_threshold: {threshold} gCO2e/kWh.")

    return result


def report(result, show_summary=False):
    """Print the final summary of the verification."""
    verify_logger.info(
        f"{len(result.errors)} errors | {len(result.warnings)} warnings | {len(result.passed)} passed."
    )
    if show_summary:
        header = "Verification Summary:"
        separator = "=" * len(header)
        verify_logger.info(f"{header}\n{separator}")
        for category, items in [
            ("ERRORS", result.errors),
            ("WARNINGS", result.warnings),
            ("PASSED", result.passed),
        ]:
            content = (
                "\n".join(f"  - {item}" for item in items) if items else "  - None"
            )
            verify_logger.info(f"{category}:\n{content}")


def _check_simulation(
    config: dict, carbon_data_year: int | None, verified_collector: VerificationResult
):
    """Check the Simulation interval parameters."""
    verify_logger.info("Verifying simulation time interval...")
    raw_start = config["desired_starttime"]
    # Default start; same rounding as SimulationTime.set_to_current_time().
    start = datetime.now().replace(second=0, microsecond=0)
    if carbon_data_year is not None:
        # If today is 29 Feb and carbon data is not for a leap year, then go to 1 March
        if 29 == start.day and 2 == start.month and carbon_data_year % 4 != 0:
            start = start.replace(month=3, day=1)
        start = start.replace(year=carbon_data_year)
    if raw_start is None or raw_start == "":
        verify_logger.info("Start not provided, using current time")
    else:
        try:
            start = datetime.strptime(raw_start, START_TIME_FORMAT)
        except (TypeError, ValueError):
            verified_collector.fail(
                f"Simulation start time {raw_start!r} must be 'YYYY-MM-DD HH:MM'."
            )
    verified_collector.start_time = start
    verified_collector.succeed(
        f"Simulation start:\t{start.strftime(START_TIME_FORMAT)}"
    )
    # A timestep of 0 never advances the clock, so the run would never end.
    if not _is_count(config["timestep"], 1):
        verified_collector.fail(
            f"Simulation timestep must be a positive integer (seconds), got {config['timestep']!r}."
        )
    else:
        verified_collector.timestep = int(config["timestep"])
        verified_collector.succeed(
            f"Simulation timestep: {verified_collector.timestep} s."
        )
    # Simulation length; setting to 1 for static analysis
    sim_length = 1
    if not _is_count(config["simulation_length"], 1):
        verified_collector.fail(
            f"Simulation length must be a positive integer (seconds), got {config['simulation_length']!r}."
        )
    else:
        sim_length = int(config["simulation_length"])
        verified_collector.succeed(f"Simulation length: {sim_length} s.")
    verified_collector.end_time = (
        last_update_time(start, sim_length, verified_collector.timestep)
        if verified_collector.ok
        else start
    )
    verified_collector.succeed(
        f"Simulation end:\t\t{verified_collector.end_time.strftime(START_TIME_FORMAT)}"
    )
    # Cluster matches policies by substring, so a typo would silently run as 'none'.
    if config["savings_policy"] not in VALID_SAVINGS_POLICIES:
        verified_collector.fail(
            f"Savings policy {config['savings_policy']!r} is not one of "
            f"{', '.join(VALID_SAVINGS_POLICIES)}."
        )
    else:
        verified_collector.savings_policy = config["savings_policy"]
        verified_collector.succeed(f"Savings policy: {config['savings_policy']!r}.")


def _check_jobs(config: dict, verified_collector: VerificationResult):
    verify_logger.info("Verifying jobs config...")
    for key in ("initial_mix", "regular_incoming_mix"):
        mix = config[key]
        if not isinstance(mix, dict) or not all(
            _is_count(count, 0) for count in mix.values()
        ):
            verified_collector.fail(
                f"jobs.{key} must map VO names to non-negative integers, got {mix!r}."
            )
        else:
            verified_collector.succeed(f"{key}: {mix or 'none'}.")
    incoming = config.get("incoming_timestep")
    if not config["regular_incoming_mix"]:
        return
    if not _is_count(incoming, 1):
        verified_collector.fail(
            f"jobs.incoming_timestep must be a positive integer (seconds) when "
            f"jobs.regular_incoming_mix is not empty, got {incoming!r}."
        )
    else:
        verified_collector.succeed(f"jobs.incoming_timestep: {incoming} s.")


def _check_cluster(config: dict, jobs, verified_collector: VerificationResult):
    verify_logger.info("Verifying cluster inventory and power profiles ...")
    csv_keys = [key for key in ("inventory_csv", "frequency_csv") if key in config]
    from_dir = "inventory_dir" in config
    if from_dir == bool(csv_keys) or (csv_keys and len(csv_keys) != 2):
        verified_collector.fail(
            "The cluster section needs either inventory_csv and frequency_csv, "
            f"or inventory_dir; found {', '.join(csv_keys + ['inventory_dir'] * from_dir) or 'none'}."
        )
        return

    try:
        if from_dir:
            load_cluster_directory(
                config["inventory_dir"],
                verified_collector,
                pattern=config.get("inventory_pattern", "*"),
                group=config["cluster_name"],
                strict=config["strict"],
            )
        else:
            load_cluster_inventory(
                config["inventory_csv"],
                config["frequency_csv"],
                verified_collector,
                cluster_name=config["cluster_name"],
                strict=config["strict"],
            )
    except (KeyError, ValueError, OSError, UnicodeDecodeError, csv.Error) as exc:
        verified_collector.fail(
            f"The cluster files cannot be loaded: {type(exc).__name__}: {exc}"
        )
        return

    if not verified_collector.worker_nodes:
        verified_collector.fail(
            f"The cluster {config['cluster_name']} has no worker nodes..."
        )
        return
    if from_dir:
        group = config["cluster_name"]
        verify_logger.info(f"Loaded machine files from '{config['inventory_dir']}' .")
        verified_collector.succeed(
            f"The cluster has {len(verified_collector.worker_nodes)} worker node(s) "
            f"({f'group {group!r}' if group is not None else 'all groups'})."
        )
    else:
        verify_logger.info(
            f"Loaded cluster inventory from '{config['inventory_csv']}' ."
        )
        verify_logger.info(f"Loaded power profiles from '{config['frequency_csv']}' .")
        verified_collector.succeed(
            f"Cluster {config['cluster_name']!r} has {len(verified_collector.worker_nodes)} worker node(s) "
            f"of {len(verified_collector.inventory)} type(s)."
        )

    # A queued job that fits no node blocks the head of the queue for the rest of the run.
    vos = {
        vo
        for key in ("initial_mix", "regular_incoming_mix")
        if isinstance(jobs[key], dict)
        for vo, count in jobs[key].items()
        if count
    }
    for vo in sorted(vos):
        cores, gb_per_core = LARGEST_JOB_BY_VO.get(vo, LARGEST_GENERIC_JOB)
        # The nodes are still idle, so this is the scheduler's own test on an empty node.
        largest_job = Job(f"{vo}-largest", 0, gb_per_core, cores)
        fitting = sum(
            node.can_schedule_job(largest_job)
            for node in verified_collector.worker_nodes
        )
        if not fitting:
            verified_collector.fail(
                f"Jobs of VO '{vo}' can need {cores} core(s) and {cores * gb_per_core} GB, "
                f"but no worker node has that much."
            )
        else:
            verified_collector.succeed(
                f"Jobs of VO '{vo}' (up to {cores} core(s) and {cores * gb_per_core} GB) fit "
                f"on {fitting} of {len(verified_collector.worker_nodes)} worker node(s)."
            )


def _check_carbon_data(config: dict, verified_collector: VerificationResult):
    """Load the rows from the start segment to the first row at or after the last update."""
    verify_logger.info("Verifying carbon intensity data ...")
    path = Path(os.path.join(config["folder"], config["filename"]))
    try:
        content = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        verified_collector.fail(f"The carbon intensity file cannot be read: {exc}")
        return

    csv_reader = csv.reader(StringIO(content))
    try:
        next(csv_reader)  # skip header
    except StopIteration:
        verified_collector.fail("The carbon intensity file cannot be read.")
        return
    start_segment = SimulationTime.find_hh_segment(verified_collector.start_time)
    rows_end = start_segment  # Will keep timestamp of the last accepted row.
    bad_timestamps = []
    bad_chrono = []
    bad_values = []
    bad_spacing = {}

    for line_number, fields in enumerate(csv_reader, start=2):
        if not any(entry.strip() for entry in fields):
            continue  # if this line has no entry
        # Parse timestamp
        try:
            timestamp = datetime.strptime(fields[0].strip(), CARBON_TIMESTAMP_FORMAT)
        except (ValueError, IndexError):
            # If the timestamp is missing or invalid, this row is useless.
            bad_timestamps.append(line_number)
            continue  # Next line
        # Check for the row to start reading entries from
        if not verified_collector.carbon_data:
            if timestamp != start_segment:
                continue
        # Check chronological order; discard if false
        elif timestamp <= rows_end:
            bad_chrono.append(line_number)
            continue
        # Check spacing between entries; do not discard
        if timestamp - rows_end > MAX_CARBON_ROW_SPACING:
            # A gap would silently stretch the previous intensity over the missing time.
            bad_spacing[line_number] = timestamp - rows_end

        # Columns 1 and 2 are the forecast and the actual intensity in gCO2e/kWh.
        values = [_parse_float(value) for value in fields[1:3]]
        if len(values) < 2 or any(value is None or value < 0 for value in values):
            bad_values.append(line_number)
            continue
        verified_collector.carbon_data.append(CarbonRecord(timestamp, *values))
        if timestamp == start_segment:
            verified_collector.succeed(
                f"The carbon_intensity file has a row for the start segment "
                f"{start_segment:%Y-%m-%d %H:%M}."
            )
        rows_end = timestamp
        if timestamp >= verified_collector.end_time:
            break

    if bad_timestamps or bad_chrono or bad_values:
        warn_msgs = []
        if bad_timestamps:
            warn_msgs.append(f"Invalid timestamp on lines {bad_timestamps}")
        if bad_chrono:
            warn_msgs.append(f"Wrong chronological order on lines {bad_chrono}")
        if bad_values:
            warn_msgs.append(f"Invalid intensity on lines {bad_values}")
        msg = f"The carbon_intensity file '{path}' has bad rows: " + "; ".join(
            warn_msgs
        )
        verified_collector.warn(msg)
    # No data from the csv
    if not verified_collector.carbon_data:
        verified_collector.fail(
            f"The carbon_intensity file '{path}' has no row for the start segment "
            f"{start_segment:%Y-%m-%d %H:%M}."
        )
        return
    # If there are large gaps between carbon intensity timestamps
    if bad_spacing:
        verified_collector.fail(
            "The carbon intensity file has large gaps at lines "
            + ", ".join(f"{line} ({gap})" for line, gap in bad_spacing.items())
        )
        return
    # If it's a 'highforecast' policy, we MUST reach the end time or beyond.
    # Otherwise, it is okay if we are within the max allowed gap.
    if rows_end < verified_collector.end_time and (
        verified_collector.savings_policy == "highforecast"
        or rows_end < verified_collector.end_time - MAX_CARBON_ROW_SPACING
    ):
        verified_collector.fail(
            f"The carbon_intensity file '{path}' ends at {rows_end:%Y-%m-%d %H:%M}, but "
            f"the last update of the run is at {verified_collector.end_time:%Y-%m-%d %H:%M}."
        )
        return
    verified_collector.succeed(
        f"The carbon_intensity file covers the run up to its last update at "
        f"{verified_collector.end_time:%Y-%m-%d %H:%M}."
    )
    verified_collector.succeed(
        f"All {len(verified_collector.carbon_data)} carbon_intensity rows inside the simulation window are valid."
    )
