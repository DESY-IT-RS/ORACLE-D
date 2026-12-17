# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================


def test_low_verbosity_logs_the_lifecycle_and_summary_only(run_simulation, base_config):
    run = run_simulation(base_config, "verbosity_low")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr

    assert "No jobs left to run or queue; Simulation ending at" in run.result.stdout
    assert "Jobs Started                               : 1" in run.result.stdout
    # Events and per-job lines are finer than low.
    assert "Simulation day" not in run.result.stdout
    assert "Starting job" not in run.result.stdout
    # The data outputs do not depend on the verbosity.
    summary_txt = (run.run_dir / "summary.txt").read_text()
    assert "Jobs Started                               : 1" in summary_txt


def test_high_verbosity_keeps_job_lines_out_of_the_terminal(
    run_simulation, base_config
):
    base_config["output"]["verbosity"] = "high"
    run = run_simulation(base_config, "verbosity_high")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    log = (run.run_dir / "simulation.log").read_text()

    assert "Starting job" not in run.result.stdout
    assert "Starting job" in log
    assert "Starting job GridPP-1 on node TESTNODE_0-001" in log


def test_frequency_change_is_logged_once_for_the_whole_cluster(
    run_simulation, base_config
):
    # The minimal node has a single frequency, so cdcd cannot clock it down: one
    # line for the cluster instead of one per node and step.
    base_config["Simulation"]["savings_policy"] = "cdcd"
    base_config["output"]["verbosity"] = "medium"

    run = run_simulation(base_config, "already_at_limit")

    assert run.result.returncode == 0, run.result.stdout + run.result.stderr
    assert 1 == run.result.stdout.count("Clocking down 2 step(s) for the whole run")
    assert 2 == run.result.stdout.count(
        "This machine, TESTNODE_0-001, is already running at its lowest frequency: 3.0 GHz."
    )
