# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

import json

import pytest


def _policy_config(base_config, fixture_paths, savings_policy):
    base_config["simulation"]["simulation_length"] = 10800
    base_config["simulation"]["timestep"] = 1800
    base_config["simulation"]["savings_policy"] = savings_policy
    base_config["cluster"]["frequency_csv"] = str(fixture_paths.multifreq_frequency_csv)
    # medium logs the policy switches (EVENT) to simulation.log.
    base_config["output"]["verbosity"] = "medium"
    return base_config


def _count_in_log(run, text):
    return (run.run_dir / "simulation.log").read_text().count(text)


@pytest.mark.parametrize(
    "savings_policy, total_kwh, total_g, peaktime_kwh, peaktime_g",
    [
        ("none", 0.70, 70.0, 0.40, 40.0),
        ("cd", 0.35, 35.0, 0.20, 20.0),
        ("cdcd", 0.28, 28.0, 0.16, 16.0),
        ("cd1721", 0.45, 45.0, 0.20, 20.0),
        ("cdcd1721", 0.40, 40.0, 0.16, 16.0),
    ],
)
def test_savings_policy_energy_and_carbon(
    run_simulation,
    base_config,
    fixture_paths,
    savings_policy,
    total_kwh,
    total_g,
    peaktime_kwh,
    peaktime_g,
):
    config = _policy_config(base_config, fixture_paths, savings_policy)

    run = run_simulation(config, savings_policy)

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr

    summary = json.loads((run.run_dir / "summary.json").read_text())

    assert summary["simulation_parameters"]["savings_policy"] == savings_policy
    assert summary["jobs"]["started"] == 1
    assert summary["jobs"]["finished"] == 0
    assert summary["duration"]["simulated_seconds"] == 10800.0
    assert summary["energy"]["total_kwh"] == pytest.approx(total_kwh)
    assert summary["energy"]["peaktime_kwh"] == pytest.approx(peaktime_kwh)
    assert summary["carbon"]["total_g"] == pytest.approx(total_g)
    assert summary["carbon"]["peaktime_g"] == pytest.approx(peaktime_g)


def test_cd1721_triggers_when_no_update_lands_exactly_on_the_hour(
    run_simulation, base_config, fixture_paths
):
    # Updates land at 16:30, 17:30, ... so the old minute-window match
    # (17:00-17:09) never fired. The boundary-crossing check must clock down
    # at the 17:30 update: 0.2 kWh for the first step, 0.1 kWh for the four
    # clocked-down steps.
    config = _policy_config(base_config, fixture_paths, "cd1721")
    config["simulation"]["desired_starttime"] = "2024-01-16 16:30"
    config["simulation"]["simulation_length"] = 14400
    config["simulation"]["timestep"] = 3600
    config["output"]["verbosity"] = "medium"

    run = run_simulation(config, "cd1721_offset")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert "It's 5:00pm: clock down 1x!" in run.result.stdout

    summary = json.loads((run.run_dir / "summary.json").read_text())

    assert summary["energy"]["total_kwh"] == pytest.approx(0.6)
    assert summary["carbon"]["total_g"] == pytest.approx(60.0)


def test_cd1721_clocks_down_only_once_with_small_timesteps(
    run_simulation, base_config, fixture_paths
):
    # With 300 s steps two updates land inside the old 17:00-17:09 window,
    # which used to clock down twice (two frequency steps). Crossing 17:00
    # must fire exactly once: 12 steps at 200 W, then 13 steps at 100 W.
    config = _policy_config(base_config, fixture_paths, "cd1721")
    config["simulation"]["simulation_length"] = 7200
    config["simulation"]["timestep"] = 300
    config["output"]["verbosity"] = "medium"

    run = run_simulation(config, "cd1721_small_steps")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert "It's 5:00pm: clock down 1x!" in run.result.stdout

    summary = json.loads((run.run_dir / "summary.json").read_text())

    assert summary["energy"]["total_kwh"] == pytest.approx(
        (12 * 200 + 13 * 100) * 300 / 3600 / 1000
    )


def test_middaymaxcd_triggers_when_no_update_lands_in_the_minute_window(
    run_simulation, base_config, fixture_paths
):
    # Updates land at 10:45, 11:45, ..., 15:45 so the old minute-window match
    # (11:30-11:39, 15:30-15:39) never fired. Crossing 11:30 must clock to the
    # minimum (80 W) and crossing 15:30 back to the maximum (200 W): 200 W for
    # the first step, 80 W for the four midday steps, 200 W for the last one.
    config = _policy_config(base_config, fixture_paths, "middaymaxcd")
    config["simulation"]["desired_starttime"] = "2024-01-16 10:45"
    config["simulation"]["simulation_length"] = 18000
    config["simulation"]["timestep"] = 3600
    config["output"]["verbosity"] = "high"

    run = run_simulation(config, "middaymaxcd_offset")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert "It's 11:30am time to clock the nodes all the way down!" in run.result.stdout
    assert "It's 3:30pm time to clock the nodes all the way up!" in run.result.stdout

    summary = json.loads((run.run_dir / "summary.json").read_text())

    assert summary["jobs"]["finished"] == 0
    assert summary["energy"]["total_kwh"] == pytest.approx(0.72)
    assert summary["energy"]["peaktime_kwh"] == pytest.approx(0.32)
    assert summary["carbon"]["total_g"] == pytest.approx(72.0)
    assert summary["carbon"]["peaktime_g"] == pytest.approx(32.0)


def test_highforecast_policy_clocks_down_while_forecast_is_high(
    run_simulation, base_config, fixture_paths
):
    config = _policy_config(base_config, fixture_paths, "highforecast")
    config["carbon_intensity"]["filename"] = "highforecast_carbon_intensity.csv"

    run = run_simulation(config, "highforecast")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr

    summary = json.loads((run.run_dir / "summary.json").read_text())

    assert summary["jobs"]["started"] == 1
    assert summary["jobs"]["finished"] == 0
    assert summary["energy"]["total_kwh"] == pytest.approx(0.55)
    assert summary["energy"]["peaktime_kwh"] == pytest.approx(0.25)
    assert summary["carbon"]["total_g"] == pytest.approx(55.0)
    assert summary["carbon"]["peaktime_g"] == pytest.approx(25.0)
