# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

from datetime import datetime, timedelta

import pytest

from util.Verification import verify_config

CARBON_HEADER = "datetime,forecast[gCO2e/kWh],actual[gCO2e/kWh],fracc,index,dataedit"


def _carbon_rows(start, end, step_minutes=30):
    rows = []
    timestamp = datetime.fromisoformat(start)
    while timestamp <= datetime.fromisoformat(end):
        rows.append(f"{timestamp:%Y-%m-%dT%H:%M:%S},100,100,0,n,")
        timestamp += timedelta(minutes=step_minutes)
    return rows


def _use_carbon_file(config, tmp_path, rows):
    (tmp_path / "carbon.csv").write_text("\n".join([CARBON_HEADER, *rows]) + "\n")
    config["carbon_intensity"]["folder"] = str(tmp_path)
    config["carbon_intensity"]["filename"] = "carbon.csv"


def _assert_error(result, *fragments):
    assert any(all(f in error for f in fragments) for error in result.errors), (
        f"no error containing {fragments}: {result.errors}"
    )


def _assert_warning(result, *fragments):
    assert any(all(f in error for f in fragments) for error in result.warnings), (
        f"no warning containing {fragments}: {result.warnings}"
    )


# ---------------------------------------------------------------------------
#   Valid configs and the loaded data
# ---------------------------------------------------------------------------


def test_minimal_config_passes_and_returns_the_loaded_data(base_config):
    result = verify_config(base_config)

    assert result.ok, result.errors
    assert result.start_time == datetime(2024, 1, 16, 16, 0)
    assert sum(result.inventory.values()) == 1
    # 21600 s in 18000 s steps: the last update is at 16:00 + 2 * 5 h = 02:00.
    assert result.carbon_data[0].timestamp == datetime(2024, 1, 16, 16, 0)
    assert result.carbon_data[-1].timestamp == datetime(2024, 1, 17, 2, 0)


def test_quarter_hour_carbon_data_is_accepted(base_config, tmp_path):
    _use_carbon_file(
        base_config, tmp_path, _carbon_rows("2024-01-16T16:00", "2024-01-17T02:00", 15)
    )

    assert verify_config(base_config).ok


def test_clock_time_start_is_resolved_once(base_config):
    base_config["simulation"]["desired_starttime"] = None

    expected_start = datetime.now().replace(second=0, microsecond=0)
    result = verify_config(base_config)

    assert result.start_time == expected_start
    # There is no carbon data for this start time
    assert 1 == len(result.errors)


# ---------------------------------------------------------------------------
#   Config values
# ---------------------------------------------------------------------------


def test_missing_entries_are_listed_together(base_config):
    del base_config["jobs"]
    del base_config["simulation"]["timestep"]

    result = verify_config(base_config)

    _assert_error(result, "simulation.timestep", "jobs.initial_mix")


@pytest.mark.parametrize(
    "section, key, value, fragment",
    [
        ("simulation", "timestep", 0, "Simulation timestep"),
        ("simulation", "simulation_length", 3600.5, "Simulation length"),
        (
            "simulation",
            "desired_starttime",
            "16.01.2024 16:00",
            "Simulation start time",
        ),
        ("simulation", "savings_policy", "None", "Savings policy"),
        ("carbon_intensity", "high_CI_threshold", "400", "high_CI_threshold"),
        ("jobs", "initial_mix", {"GridPP": -1}, "jobs.initial_mix"),
    ],
)
def test_invalid_values_are_errors(base_config, section, key, value, fragment):
    base_config[section][key] = value

    _assert_error(verify_config(base_config), fragment)


def test_regular_incoming_jobs_need_a_positive_incoming_timestep(base_config):
    base_config["jobs"]["regular_incoming_mix"] = {"GridPP": 1}
    base_config["jobs"]["incoming_timestep"] = 0

    _assert_error(verify_config(base_config), "jobs.incoming_timestep")


def test_all_problems_are_reported_together(base_config):
    base_config["simulation"]["savings_policy"] = "sometimes"
    base_config["carbon_intensity"]["filename"] = "missing.csv"
    base_config["cluster"]["cluster_name"] = "NOPE"

    result = verify_config(base_config)

    assert len(result.errors) == 3
    _assert_error(result, "Savings policy")
    _assert_error(result, "carbon intensity file cannot be read")
    _assert_error(result, "The cluster NOPE has no worker nodes")


# ---------------------------------------------------------------------------
#   Cluster
# ---------------------------------------------------------------------------


def test_cluster_loader_errors_are_reported(base_config, tmp_path):
    base_config["cluster"]["inventory_csv"] = str(tmp_path / "missing.csv")

    _assert_error(verify_config(base_config), "cluster files cannot be loaded")


@pytest.mark.parametrize(
    "vo, cores, memory", [("ATLAS", 8, 16), ("LHCb", 8, 32), ("CMS", 8, 8)]
)
def test_jobs_that_fit_no_node_are_an_error(base_config, vo, cores, memory):
    # The minimal node has 2 threads and 8 GB.
    base_config["jobs"]["regular_incoming_mix"] = {vo: 1}

    _assert_error(
        verify_config(base_config), f"VO '{vo}'", f"{cores} core(s) and {memory} GB"
    )


# ---------------------------------------------------------------------------
#   Carbon-intensity file
# ---------------------------------------------------------------------------


def test_start_before_the_carbon_file_is_an_error(base_config):
    base_config["simulation"]["desired_starttime"] = "2024-01-15 16:00"

    _assert_error(
        verify_config(base_config), "no row for the start segment 2024-01-15 16:00"
    )


def test_carbon_file_ending_before_the_last_update_is_okay(base_config, tmp_path):
    # The window nominally ends at 22:00, but the second 5 h step runs the last update at 02:00.
    # A 5h time gap is not recommended for simulation, but is here to verify carbon data.
    _use_carbon_file(
        base_config, tmp_path, _carbon_rows("2024-01-16T16:00", "2024-01-17T01:30")
    )

    result = verify_config(base_config)

    assert len(result.carbon_data) == 20


@pytest.mark.parametrize(
    "edit, fragment",
    [
        (
            lambda rows: rows.insert(3, "garbage,100,100,0,n,"),
            "Invalid timestamp on lines [5]",
        ),
        (
            lambda rows: rows.insert(3, rows[2]),
            "Wrong chronological order on lines [5]",
        ),
        (
            lambda rows: rows.insert(4, "2024-01-16T18:00:00,abc,xyz,0,n,"),
            "Invalid intensity on lines [6]",
        ),
        (
            lambda rows: rows.insert(4, "2024-01-16T18:00:00,100,,0,n,"),
            "Invalid intensity on lines [6]",
        ),
        (
            lambda rows: rows.insert(4, "2024-01-16T18:00:00,-3,100,0,n,"),
            "Invalid intensity on lines [6]",
        ),
    ],
)
def test_bad_rows_inside_the_window_are_warnings(base_config, tmp_path, edit, fragment):
    rows = _carbon_rows("2024-01-16T16:00", "2024-01-17T02:00")
    edit(rows)
    _use_carbon_file(base_config, tmp_path, rows)

    result = verify_config(base_config)

    _assert_warning(result, "has bad rows:", fragment)
    assert len(result.carbon_data) == 21


def test_large_gaps_inside_the_window_are_errors(base_config, tmp_path):
    rows = _carbon_rows("2024-01-16T16:00", "2024-01-17T02:00")
    rows.__delitem__(4)
    _use_carbon_file(base_config, tmp_path, rows)

    result = verify_config(base_config)

    assert (
        "The carbon intensity file has large gaps at lines 6 (1:00:00)" in result.errors
    )


def test_bad_rows_outside_the_window_are_ignored(base_config, tmp_path):
    rows = [
        "2024-01-16T15:30:00,,,0,n,",
        *_carbon_rows("2024-01-16T16:00", "2024-01-17T02:00"),
        "2024-01-17T02:30:00,,,0,n,",
    ]
    _use_carbon_file(base_config, tmp_path, rows)

    assert verify_config(base_config).ok


# ---------------------------------------------------------------------------
#   Report of passed checks
# ---------------------------------------------------------------------------


def test_every_check_of_a_valid_config_reports_a_success(base_config):
    result = verify_config(base_config)

    assert "All required config entries are present." == result.passed[0]
    assert "Simulation start:\t2024-01-16 16:00" == result.passed[1]
    assert "Simulation timestep: 18000 s." == result.passed[2]
    assert "Simulation length: 21600 s." == result.passed[3]
    assert "Simulation end:\t\t2024-01-17 02:00" == result.passed[4]
    assert "Savings policy: 'none'." == result.passed[5]
    assert "initial_mix: {'GridPP': 1}." == result.passed[6]
    assert "regular_incoming_mix: none." == result.passed[7]
    assert "Cluster 'TEST' has 1 worker node(s) of 1 type(s)." == result.passed[8]
    assert (
        "Jobs of VO 'GridPP' (up to 1 core(s) and 2 GB) fit on 1 of 1 worker node(s)."
        == result.passed[9]
    )
    assert (
        "The carbon_intensity file has a row for the start segment 2024-01-16 16:00."
        == result.passed[10]
    )
    assert (
        "The carbon_intensity file covers the run up to its last update at 2024-01-17 02:00."
        == result.passed[11]
    )
    assert (
        "All 21 carbon_intensity rows inside the simulation window are valid."
        == result.passed[12]
    )
    assert "carbon_intensity.high_CI_threshold: 400 gCO2e/kWh." == result.passed[13]
    assert len(result.passed) == 14


def test_failed_check_replaces_its_success(base_config):
    base_config["simulation"]["savings_policy"] = "sometimes"

    result = verify_config(base_config)

    assert 13 == len(result.passed)
    assert 1 == len(result.errors)
    assert not any("savings_policy" in m for m in result.passed)
    assert (
        "Savings policy 'sometimes' is not one of none, cd, cdcd, cd1721, cdcd1721, middaymaxcd, highforecast."
        == result.errors[0]
    )


def _use_node_dir(config, node_dir, cluster_name=None):
    del config["cluster"]["inventory_csv"], config["cluster"]["frequency_csv"]
    config["cluster"]["inventory_dir"] = str(node_dir)
    config["cluster"]["cluster_name"] = cluster_name


def test_inventory_dir_config_loads_one_node_per_machine(base_config, fixture_paths):
    _use_node_dir(base_config, fixture_paths.node_dir)

    result = verify_config(base_config)

    assert result.ok, result.errors
    assert result.inventory == {"node-a.test": 1, "node-b.test": 1}
    assert [node.hostname for node in result.worker_nodes] == [
        "node-a.test",
        "node-b.test",
    ]


def test_inventory_dir_cluster_name_filters_on_group(base_config, fixture_paths):
    _use_node_dir(base_config, fixture_paths.node_dir, cluster_name="NOPE")

    _assert_error(verify_config(base_config), "The cluster NOPE has no worker nodes")


@pytest.mark.parametrize(
    "keys",
    [(), ("inventory_csv",), ("inventory_csv", "frequency_csv", "inventory_dir")],
)
def test_cluster_needs_exactly_one_data_source(base_config, fixture_paths, keys):
    cluster = base_config["cluster"]
    cluster["inventory_dir"] = str(fixture_paths.node_dir)
    for key in ("inventory_csv", "frequency_csv", "inventory_dir"):
        if key not in keys:
            del cluster[key]

    _assert_error(verify_config(base_config), "either inventory_csv and frequency_csv")
