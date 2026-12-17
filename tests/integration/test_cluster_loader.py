# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

import json
import subprocess
import sys
from pathlib import Path

import pytest

from cluster.ClusterLoader import load_cluster_directory, load_cluster_inventory
from cluster.WorkerNode import WorkerNode
from util.Verification import VerificationResult

FREQUENCY_HEADER = "hostname,type,subtype,latest measurement,frequency_power_hepscore\n"
INVENTORY_HEADER = (
    "representative,timestamp_check,number_machines,number_decommissioned,type,subtype,"
    "comment,manufacturer,model,cpu_model,hepscore,installation_date,"
    "cluster(main_Puppet_hostgroup),total_cores,total_threads,total_mem_in_Gb,"
    "power_min_60d,power_max_60d\n"
)


def test_load_cluster_inventory_from_minimal_csvs(fixture_paths):
    result = VerificationResult()
    load_cluster_inventory(
        fixture_paths.inventory_csv,
        fixture_paths.frequency_csv,
        result,
        cluster_name="TEST",
        strict=True,
    )

    assert len(result.inventory) == 1

    node_type, quantity = next(iter(result.inventory.items()))
    assert node_type == "TESTNODE_0"
    assert quantity == 1

    assert len(result.worker_nodes) == 1
    worker_node = result.worker_nodes[0]

    assert isinstance(worker_node, WorkerNode)
    assert worker_node.hostname == "TESTNODE_0-001"
    assert worker_node.number_of_cores == 2
    assert worker_node.max_RAM == 8.0
    assert worker_node.powerusage_idle == 50.0 / 3600
    assert worker_node.frequencies_available == [3.0]
    assert worker_node.HEPScore_vs_frequency == [1939.60]


def test_load_cluster_inventory_respects_cluster_filter(fixture_paths):
    result = VerificationResult()
    load_cluster_inventory(
        fixture_paths.inventory_csv,
        fixture_paths.frequency_csv,
        result,
        cluster_name="OTHER",
        strict=True,
    )

    assert result.inventory == {}
    assert result.worker_nodes == []


def test_load_cluster_inventory_strict_raises_on_malformed_frequency_entry(
    tmp_path, fixture_paths
):
    frequency_csv = tmp_path / "frequency.csv"
    frequency_csv.write_text(
        FREQUENCY_HEADER + "test-node,TESTNODE,0,2024-01-01T00:00:00,3000_200\n"
    )

    with pytest.raises(ValueError):
        load_cluster_inventory(
            fixture_paths.inventory_csv,
            frequency_csv,
            VerificationResult(),
            cluster_name="TEST",
            strict=True,
        )


def test_load_cluster_inventory_lenient_skips_malformed_frequency_entry(
    tmp_path, fixture_paths
):
    frequency_csv = tmp_path / "frequency.csv"
    frequency_csv.write_text(
        FREQUENCY_HEADER
        + "test-node,TESTNODE,0,2024-01-01T00:00:00,3000_200,3000_200_1939.60\n"
    )

    result = VerificationResult()
    load_cluster_inventory(
        fixture_paths.inventory_csv,
        frequency_csv,
        result,
        cluster_name="TEST",
        strict=False,
    )

    assert len(result.inventory) == 1

    worker_node = result.worker_nodes[0]

    assert worker_node.frequencies_available == [3.0]
    assert worker_node.HEPScore_vs_frequency == [1939.60]


def test_load_cluster_inventory_strict_raises_on_missing_frequency_data(
    tmp_path, fixture_paths
):
    frequency_csv = tmp_path / "frequency.csv"
    frequency_csv.write_text(
        FREQUENCY_HEADER
        + "other-node,OTHERNODE,0,2024-01-01T00:00:00,3000_200_1939.60\n"
    )

    with pytest.raises(KeyError):
        load_cluster_inventory(
            fixture_paths.inventory_csv,
            frequency_csv,
            VerificationResult(),
            cluster_name="TEST",
            strict=True,
        )


def test_load_cluster_inventory_lenient_skips_node_without_frequency_data(
    tmp_path, fixture_paths
):
    frequency_csv = tmp_path / "frequency.csv"
    frequency_csv.write_text(
        FREQUENCY_HEADER
        + "other-node,OTHERNODE,0,2024-01-01T00:00:00,3000_200_1939.60\n"
    )

    result = VerificationResult()
    load_cluster_inventory(
        fixture_paths.inventory_csv,
        frequency_csv,
        result,
        cluster_name="TEST",
        strict=False,
    )

    assert result.inventory == {}
    assert result.worker_nodes == []


def test_load_cluster_inventory_strict_raises_on_invalid_numeric_inventory_value(
    tmp_path, fixture_paths
):
    inventory_csv = tmp_path / "inventory.csv"
    inventory_csv.write_text(
        INVENTORY_HEADER
        + "test-node,2024-01-01T00:00:00,not-a-number,0,TESTNODE,0,,,Test Model,Test CPU,"
        "1939.60,2024,TEST,1,2,8,50,200\n"
    )

    with pytest.raises(ValueError):
        load_cluster_inventory(
            inventory_csv,
            fixture_paths.frequency_csv,
            VerificationResult(),
            cluster_name="TEST",
            strict=True,
        )


def test_load_cluster_inventory_lenient_skips_invalid_numeric_inventory_value(
    tmp_path, fixture_paths
):
    inventory_csv = tmp_path / "inventory.csv"
    inventory_csv.write_text(
        INVENTORY_HEADER
        + "test-node,2024-01-01T00:00:00,not-a-number,0,TESTNODE,0,,,Test Model,Test CPU,"
        "1939.60,2024,TEST,1,2,8,50,200\n"
    )

    result = VerificationResult()
    load_cluster_inventory(
        inventory_csv,
        fixture_paths.frequency_csv,
        result,
        cluster_name="TEST",
        strict=False,
    )

    assert result.inventory == {}
    assert result.worker_nodes == []


# ---------------------------------------------------------------------------
#   One inventory JSON file per machine
# ---------------------------------------------------------------------------


def _copy_nodes(fixture_paths, tmp_path, edit=None):
    """Copy the node fixtures to tmp_path, applying edit(name, node) to each JSON node."""
    for path in fixture_paths.node_dir.iterdir():
        text = path.read_text()
        if path.name.startswith("inv_"):
            node = json.loads(text)
            if edit is not None:
                edit(path.name, node)
            text = json.dumps(node)
        (tmp_path / path.name).write_text(text)
    return tmp_path


def _load_directory(node_dir, **kwargs):
    result = VerificationResult()
    load_cluster_directory(node_dir, result, **kwargs)
    return result


def test_load_cluster_directory_builds_one_node_per_machine_file(fixture_paths):
    result = _load_directory(fixture_paths.node_dir, strict=True)

    assert result.inventory == {"node-a.test": 1, "node-b.test": 1}
    assert [node.hostname for node in result.worker_nodes] == [
        "node-a.test",
        "node-b.test",
    ]
    assert any("clush_command" in warning for warning in result.warnings)

    node_a, node_b = result.worker_nodes
    assert node_a.number_of_cores == 2
    assert node_a.max_RAM == 8.0
    assert node_a.powerusage_idle == 50.0 / 3600
    assert node_a.frequencies_available == [3.0]
    assert node_a.HEPScore_vs_frequency == [1939.60]
    assert node_a.cpu_model == "Test CPU"
    assert node_a.year == 2024

    assert node_b.number_of_cores == 4
    assert node_b.max_RAM == 16.0
    assert node_b.frequencies_available == [3.0, 2.0]
    assert node_b.HEPScore_vs_frequency == [2000.0, 1500.0]
    assert node_b.year == 2022


def test_load_cluster_directory_filters_on_group_and_pattern(fixture_paths):
    result = _load_directory(fixture_paths.node_dir, group="OTHER")
    assert result.inventory == {"node-b.test": 1}

    result = _load_directory(fixture_paths.node_dir, pattern="*node-a*")
    assert result.inventory == {"node-a.test": 1}


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda n: n["power_consumption"].update(idle=0.0), "power_consumption.idle"),
        (
            lambda n: n["power_consumption"]["cpu_frequency_dependence"].update(
                cpu_frequency_Mhz=[], power_W=[], hepscore=[]
            ),
            "no cpu_frequency_dependence points",
        ),
        (
            lambda n: n["power_consumption"]["cpu_frequency_dependence"].update(
                hepscore=[]
            ),
            "differ in length",
        ),
        (lambda n: n["cpu"].update(vcores_per_machine=8), "vcores_per_machine"),
        (lambda n: n.update(installation_date="2024"), "installation_date"),
        (lambda n: n.pop("ramList"), "ramList"),
    ],
)
def test_load_cluster_directory_incomplete_node(fixture_paths, tmp_path, edit, message):
    def edit_node_b(name, node):
        if "node-b" in name:
            edit(node)

    node_dir = _copy_nodes(fixture_paths, tmp_path, edit_node_b)

    with pytest.raises(ValueError, match=message):
        _load_directory(node_dir, strict=True)

    result = _load_directory(node_dir, strict=False)
    assert result.inventory == {"node-a.test": 1}
    assert any(message in warning for warning in result.warnings)


def test_load_cluster_directory_duplicate_node_id(fixture_paths, tmp_path):
    node_dir = _copy_nodes(
        fixture_paths, tmp_path, lambda name, node: node.update(node_id="same.test")
    )

    with pytest.raises(ValueError, match="Duplicate node_id 'same.test'"):
        _load_directory(node_dir, strict=True)

    result = _load_directory(node_dir, strict=False)
    assert result.inventory == {"same.test": 1}


def test_load_cluster_directory_missing_directory(tmp_path):
    with pytest.raises(FileNotFoundError):
        _load_directory(tmp_path / "missing")


def test_converted_default_csvs_give_the_same_nodes_as_the_csv_loader(tmp_path):
    data_dir = Path(__file__).resolve().parents[2] / "data" / "cluster"
    subprocess.run(
        [
            sys.executable,
            str(data_dir / "csv_to_machine_json.py"),
            str(data_dir / "default-machinegroups_inventory.csv"),
            str(data_dir / "default-frequency_dependence.csv"),
            str(tmp_path),
        ],
        check=True,
        capture_output=True,
    )
    csv_result = VerificationResult()
    load_cluster_inventory(
        data_dir / "default-machinegroups_inventory.csv",
        data_dir / "default-frequency_dependence.csv",
        csv_result,
        cluster_name="DEFAULT",
    )
    json_result = _load_directory(tmp_path, group="DEFAULT")

    def describe(node):
        return (
            node.hostname,
            node.number_of_cores,
            node.max_RAM,
            node.powerusage_idle,
            node.frequencies_available,
            node.powers_available,
            node.HEPScore_vs_frequency,
            node.cpu_model,
            node.year,
        )

    assert len(json_result.worker_nodes) == 310
    assert [describe(n) for n in json_result.worker_nodes] == [
        describe(n) for n in csv_result.worker_nodes
    ]
