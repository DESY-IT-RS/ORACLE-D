# The ORACLE-D Framework
<!-- ALL-CONTRIBUTORS-BADGE:START - Do not remove or modify this section -->
[![All Contributors](https://img.shields.io/badge/all_contributors-1-orange.svg?style=flat-square)](#contributors-)
<!-- ALL-CONTRIBUTORS-BADGE:END -->

## Description
The Optimised Resource Analysis and Carbon Legacy Estimator for Data centres (ORACLE-D) Framework is a framework for simulating different types of compute nodes, seeing how they deal with incoming jobs, and how much power consumed/carbon emitted in doing so. The initial idea was to use this to investigate how energy consumption and/or carbon usage can be reduced an average Grid computing site. This software was written in Python3

## Project status
Version 0.1.0 has been presented at the 2024 HEPiX Spring Workshop in Paris.   

Release Date | Version Number | Release Name | DOI link |
| :------------: | :------------: | :------------: | :------: |
| ------     | LATEST |  ------        | <a href="https://doi.org/10.5281/zenodo.20720295"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.20720295.svg" alt="LATEST"></a> |
| 2026-07-17 | 1.1.0  | Betelgeuse     | <a href="https://doi.org/10.5281/zenodo.21416697"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.21416697.svg" alt="v1.1.0"></a> |
| 2026-03-31* | 1.0.0  | Antares       | <a href="https://doi.org/10.5281/zenodo.20720296"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.20720296.svg" alt="v1.0.0"></a> |

\* Due to a technical issue, the DOI for Antares was generated on the 2026-06-17, but the code for the release was frozen on 2026-03-31, and the DOI generated on that date for this repository no longer works. 

## Current Functionality
The simulation framework is designed to simulate the amount of energy and carbon used* when a computing site[1] performing work[2] is run in different ways[3]. The simulation is modular so [1],[2] and[3] are easily editable. 

\* All the nodes that make up the computing site output the amount of energy they have used every time-step (10 minutes), this is also multiplied by the carbon intensity of the UK grid to estimate the carbon emissions per time-step.

[1] A computing site is made up solely of a specified type(s) and number(s) of compute nodes defined in src/cluster/WorkerNode.py which run work.

[2] The work that the nodes run is made up jobs that are specified in src/jobs/VOJobFactory.py, and are inserted into the simulation either at the beginning of the simulation or at fixed durations throughout the simulation in src/jobs/JobScheduler.py.

[3] The different saving policies that the simulation can be run with are specified via a setting in config.json. This policy changes the frequency the nodes are run at and at what times of day this is done. Current running options are

| Running Flag    | Description |
| :------------:  | :------ |
| none            |  Run the nodes as standard  |
| cd              |  Runs all the nodes clocked down one frequency step from the reported maximum frequency for the entire duration of the simulation    | 
| cdcd            |  Runs all the nodes clocked down two frequency steps from the reported maximum frequency for the entire duration of the simulation      |
| cd1721          |  Runs all the nodes clocked down one frequency step from the reported maximum frequency only between the hours of 5pm and 9pm  |
| cdcd1721        |  Runs all the nodes clocked down two frequency steps from the reported maximum frequency only between the hours of 5pm and 9pm   |
| middaymaxcd     |  Runs all the nodes clocked down to the minimum running frequency reported by the machine only between the hours of 11:30am and 15:30pm |
| highforecast    |  Runs all the nodes clocked down one frequency step from the reported maximum frequency only when the forecasted usage is high (> 400gCO2e/kWh)   |


The Simulation has two encoded end conditions
  1) All the jobs sent to the cluster have been completed
  2) The amount of time in seconds specified with self._simulation_length has passed

**Outputs**
-  Number of jobs started and finished. 
-  Total and Peak-time (17h-21h) Estimated Energy used in kWh.
-  Total and Peak-time Estimated Carbon (C02e) used in kg.
-  Total and average CPU duration.
-  Total real-time and simulated-time passed.
-  Average occupancy of the cluster

### Package Dependencies
ORACLE-D package metadata, supported Python version, runtime dependencies, and optional dependency groups are defined in `pyproject.toml`. The `requirements.txt` file references that project metadata for pip-based environment setup.

For those that use pip and venv to manage environment, you can run these commands that create a virtual environment called 'venv' to hold the environment needed for the project. 
```
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

### Running tests
The automated tests live under `tests/` and are run with `pytest`. They use the
small deterministic input files in `tests/fixtures/` rather than the full
default data set, so they are intended to be quick integration checks.

To install the test dependencies and run the full suite:
```
python3 -m pip install -e ".[test]"
python3 -m pytest
```

The integration tests currently check that:
- cluster inventory and frequency CSV files, or a directory of per-machine JSON files, can be loaded into worker nodes;
- malformed or incomplete CSV data or machine files raise an error with `strict` enabled and are logged and skipped otherwise;
- `src/Main.py --config ...` accepts an explicit configuration file;
- a minimal GridPP simulation completes and writes its run directory outputs;
- the generated `summary.json` contains the expected metrics and preserved simulation parameters;
- each savings policy (`cd`, `cdcd`, `cd1721`, `cdcd1721`, `middaymaxcd`, `highforecast`) produces the exactly expected total and peak-time energy and carbon values;
- jobs from `regular_incoming_mix` are submitted at the configured interval and started when capacity allows;
- the time-of-day policies (`cd1721`, `middaymaxcd`) switch exactly once at each boundary time, whatever the timestep and start time;
- the carbon-intensity pointer keeps up with the half-hour segments when a timestep spans more than one segment;
- the start-up verification reports every config and data problem at once and stops the run before a run directory is created (see [Start-up verification](#start-up-verification));
- jobs from `regular_incoming_mix` are submitted at the configured interval and started when capacity allows;
- jobs that do not fit wait in the queue, start as soon as cores are freed, and keep the simulation running until the queue is empty;
- optionally, the standard `config.json` run agrees with the reference output in `tests/fixtures/default/logs/runs/test/summary.json`, ignoring only wall-clock runtime fields.

A short description of every individual test is kept in `tests/README.md`.

For a faster targeted run while working on the simulation path, use:
```
python3 -m pytest tests/integration
```
The tests create temporary run directories through pytest fixtures, so they should not write new output into the repository's normal `logs/runs/` directory. The default-config reference test is optional because it is slower. It uses fixture copies of the default config, default cluster CSVs, carbon-intensity CSV, and reference output under `tests/fixtures/default/`, then writes its new run output to a pytest temporary directory. To include it, set:
```
ORACLE_D_RUN_DEFAULT_REFERENCE_TEST=1 python3 -m pytest tests/integration/test_default_config_reference.py
```

That test runs the same command as the first-run smoke test below,
`python3 src/Main.py`, with the fixture copy of `config.json`, and compares the
generated `summary.json` to
`tests/fixtures/default/logs/runs/test/summary.json`.

## Getting started with the first run
To run this simulation in this folder type the command:
```
python3 src/Main.py
```
By default, this reads `config.json` from the repository root. To run with a
different configuration file, pass it explicitly:
```
python3 src/Main.py --config path/to/config.json
```
Both commands accept `--verify-only`.
The default running mode is to run 50,000 'GridPP' jobs on the default DESY Grid compute cluster without any special running conditions at medium verbosity. This could run for a couple of minutes and produce a log output, and the folder logs/runs/[DATE]_RF20PMTest-50000GridPP-Base with the summary of the output. The information of grid carbon intensity is taken from data/de_carbon_Intensity_2024_15min.csv. This can be compared to the folder that exists already in the folder which takes the same job mix started at the same time. This is equivalent to the default reference test described in the previous section.


## Start-up verification
Before any simulation or file writing occurs, `src/util/Verification.py` checks the configuration and input data files. It verifies that all required keys are present, validates simulation parameters (such as time steps and save policies), ensures the cluster inventory can be loaded, and verifies that the carbon-intensity data covers the requested window.

The verification module logs its progress as it performs these checks. It collects every problem, such as missing configuration entries, invalid start times, or unreadable data files, and exits with code 1 if any errors are found.

To only run the checks and see a report:
```
python3 src/Main.py --config path/to/config.json --verify-only
```
With `--verify-only` the program outputs a collated report of all errors, warnings, and successful checks, then halts execution. A normal run will also report the count of errors and warnings found before starting the simulation.
For example, a report generated in `--verify-only` mode with a misspelled savings policy:
```
Verification Summary:
=====================
ERRORS:
  - Simulation.savings_policy 'sometimes' is not one of none, cd, cdcd, cd1721, cdcd1721, middaymaxcd, highforecast.
WARNINGS:
  - None
PASSED:
  - All required config entries are present.
  - Simulation start:	2024-01-16 16:00
  - simulation_length: 21600 s.
  - timestep: 18000 s.
  - Simulation end:		2024-01-17 02:00
  - initial_mix: {'GridPP': 1}.
  - regular_incoming_mix: none.
  - Cluster 'TEST' has 1 worker node(s) of 1 type(s).
  - Jobs of VO 'GridPP' (up to 1 core(s) and 2 GB) fit on 1 of 1 worker node(s).
  - The carbon_intensity file has a row for the start segment 2024-01-16 16:00.
  - The carbon_intensity file covers the run up to its last update at 2024-01-17 02:00.
  - All 21 carbon_intensity rows inside the simulation window are valid.
  - carbon_intensity.high_CI_threshold: 400 gCO2e/kWh.
```

It reports what would otherwise make a run hang, crash part-way, or silently produce wrong numbers:
- missing config entries, a `simulation_length` or `timestep` that is not a positive integer, a `desired_starttime` that is not `YYYY-MM-DD HH:MM` or `null`, a `savings_policy` that is not exactly one of the policies above, a non-numeric `high_CI_threshold`, job counts that are not non-negative integers, and a missing or non-positive `incoming_timestep` when `regular_incoming_mix` is not empty;
- a cluster section without exactly one data source (`inventory_csv` and `frequency_csv`, or `inventory_dir`), cluster files the cluster loader cannot read (with `strict` true, every malformed row or incomplete machine file), and a cluster with no worker nodes, for example because `cluster_name` matches no inventory row;
- a VO in the job mixes whose largest job (cores and memory) fits on no node type, since such a job would block the queue for the rest of the run;
- a carbon-intensity file that cannot be read or does not cover the simulated window. The window starts at the half-hour segment containing the start time and ends at the first row at or after the last update. The last update is at `start + ceil(simulation_length / timestep) * timestep`, so it can lie up to one timestep beyond `start + simulation_length`. Within the window, timestamps must be strictly increasing with at most 30 minutes between rows (15-minute data is fine), and every forecast and actual value must be a non-negative number.

An invalid `output.verbosity` is only a warning; ORACLE-D then uses `medium`.

If `desired_starttime` is `null`, the simulation starts at the current time, rounded down to the minute. The resolved start time is included in `summary.json`; the run directory’s `config.json` retains null.

## Configuration
The simulation is configured via a JSON config file. The default is `config.json` in the repository root, and another file can be selected with `--config`. In there, all relevant parameters are specified. They are split into several sections dealing with the different parts of the code.

### Simulation
The parameters that can be changed for the simulation include:

| Variables to edit  | Description |
| :------------: | :------ |
| desired_starttime          | The time at which the simulation starts, as `"YYYY-MM-DD HH:MM"`. `null` uses the current clock time.  |
| simulation_length   | The maximum duration that the will simulation will run for in seconds | 
| timestep   | The timestep the simulation does in between each update in seconds | 
| savings_policy   | The savings policy specified in an earlier section. The options are "none", "cd", "cdcd", "cd1721", "cdcd1721", "middaymaxcd", and "highforecast". | 

### carbon_intensity
The parameters that define information on the carbon intensity. They include:

| Variables to edit  | Description |
| :------------: | :------ |
| folder          | The folder where the carbon intensity data is stored. The file must cover the whole simulated window, see [Start-up verification](#start-up-verification).  |
| filename   | The filename of the carbon intensity data | 
| high_CI_threshold   | The threshold of what is considered a high carbon intensity in gCO2e/kWh | 

### jobs
In this part of the config, the type of jobs that the simpulation will run are specified. The relevant parameters are:

| Variables to edit  | Description |
| :------------: | :------ |
| initial_mix          | The initial mix of jobs submitted to the cluster. The format is a dictionary with the type of jobs as key and the number as value. Currently implemented are the jobtypes "ATLAS", "LHCb" and "GridPP". With any other name, a basic job will be run. |
| regular_incoming_mix   | A mix of jobs that gets submitted at regular intervals. The format is the same as initial_mix. If left empty, no jobs will be refilled. | 
| incoming_timestep   | The timestep between job submissions | 

### output
This part controls how much the run reports and where its output goes.

| Variables to edit  | Description |
| :------------: | :------ |
| verbosity | Controls logging detail. Valid values are `"low"`, `"medium"`, and `"high"`.|
| log_dir | Optional. Directory where per-run log folders are written. Defaults to `logs/runs`. |
| run_label | Optional. Human-readable label added to the run folder name. If omitted, the label is generated from the number of initial jobs and the savings policy. |

Each simulation run creates a folder named like `YYYY-MM-DD_HH-MM-SS_<run-label>` under `logs/runs/`. The folder contains `simulation.log`, `summary.txt`, `summary.json`, and a copy of the run `config.json`.
The `summary.json` file contains both the simulation parameters and the final summary metrics for machine-readable comparisons between runs.

All messages go through one logger with two outputs: the terminal and `simulation.log` in the run folder. The verbosity selects the finest level that is logged; each setting includes everything above it:

| Verbosity | Level | Adds |
| :------------: | :------------: | :------ |
| `low` | `INFO` | the run lifecycle: simulation parameters, start, end condition, summary, plus warnings and errors |
| `medium` | `EVENT` | events in simulation time: each new simulation day, every savings-policy switch (one line for the whole cluster, with the number of nodes already at their frequency limit), high-forecast decisions, job refills |
| `high` | `DETAIL` | the start and finish of every job |
| `debug` | `DEBUG` | per-timestep internals, such as the current time and nodes that cannot change frequency |

The terminal shows the same messages without the per-job `DETAIL` lines, which go to `simulation.log` only. `parameters.txt`, `summary.txt` and `summary.json` are written at every verbosity.

If `output.verbosity` is not one of these values, the start-up verification warns and ORACLE-D defaults to `high`.

### cluster

The parameters for the cluster include:

| Variables to edit  | Description |
| :------------: | :------ |
| cluster_name          | The name of the cluster: the `cluster(main_Puppet_hostgroup)` column of the inventory CSV, or the `group` field of the machine files. With `inventory_dir`, `null` takes every machine.  |
| inventory_csv   | The csv file with the inventory file of the cluster | 
| frequency_csv   | The csv file with frequency dependence of the cluster | 
| inventory_dir   | Instead of the two csv files: a directory with one inventory JSON file per machine (see [Per-machine inventory files](#per-machine-inventory-files)) | 
| inventory_pattern   | Optional, with `inventory_dir`: glob pattern of the machine files, default `*` | 
| strict   | Whether the program should terminate when incomplete cluster data is found (a malformed frequency entry, an incomplete machine file) or simply log and continue. | 

## Adding Extra Options
If you want to amend the measurements for each node or add different types of node not yet in the simulation. This needs to be done at the bottom of src/cluster/WorkerNode.py.

To add new machines you will need the following information:
- name
- number of (hyper)threads
- amount of memory available to the node
- the value of the power displaced when node is IDLE
- the value of the power displaced when the node is fully occupied with work at its maximum frequency value
- HEPScore value for the node at its maximum frequency value
- (optional) the value of the power displaced of a fully occupied node at its alternative frequency values
- (optional) the HEPScore value of a fully occupied node at its alternative frequency values


## Custom cluster makeup
While ORACLE-D is shipped with a demo cluster makeup, it is designed to be easily adapted to other datacentres. For that, two datafiles are required: the inventory and the frequency dependence. Both filenames should be specified in config.json.

The format of the file is a csv with the following columns:

| Header entry  | Description |
| :------------: | :------ |
| type | The name of the type of nodes  |
| subtype   | The name of the subtype of nodes. Allows for greater flexibility in naming convention. The full name will be type_subtype | 
| number_machines   | The number of machines in each subtype | 
| total_threads   | The number of threads per machine | 
| total_mem_in_Gb | The amount of memory per machine in Gb |
| power_min_60d | The minimal power the machine draws, i.e. the idle power |
| model | The model of the machine (optional) |
| cpu_model | The cpu of the machine (optional) | 
| installation_date | The installation date of the machine (optional) | 

The format of the frequency filename is: TODO

### Per-machine inventory files
Instead of the two CSV files, `cluster.inventory_dir` can point to a directory with one JSON file per machine, as written by the SUSFECIT inventory script (`collect_hw_facts.py`). Each file becomes one worker node named after its `node_id`; there are no node types, and the run summary lists every machine once. Files matching `inventory_pattern` that are not JSON objects (such as the `clush_command` the script leaves next to them) are skipped with a warning.

The fields read are:

| Field  | Used as |
| :------------: | :------ |
| node_id | The hostname of the worker node |
| group | Compared with `cluster_name` (unless that is `null`) |
| number_of_vcores | The number of threads; must equal `cpu.vcores_per_machine` when that is given |
| ramList | The memory: the sum of `number_of_modules * storage_per_module_gb` |
| power_consumption.idle | The idle power in W; must be positive |
| power_consumption.cpu_frequency_dependence | The lists `cpu_frequency_Mhz`, `power_W` and `hepscore`, one entry per frequency; they must be non-empty and of equal length |
| cpu.model | The cpu of the machine |
| installation_date | The installation date, `YYYY-MM-DD` |

A machine file without these values is incomplete: with `strict` true the run stops, otherwise the machine is skipped with a warning.

No machine files are shipped. To run the default cluster from per-machine files, write its 310 machines, one file each, into a directory of your choice and point `cluster.inventory_dir` at it:

```
python3 data/cluster/csv_to_machine_json.py data/cluster/default-machinegroups_inventory.csv \
    data/cluster/default-frequency_dependence.csv <out_dir>
```

The files hold only the fields listed above; the simulation ignores every other field of the inventory template, so complete files from the inventory script load the same way. The installation date is the CSV year on 1 January, and the memory is one module of the machine's total. The machines are named `<type>_<subtype>-NNN` as by the CSV loader and the files are numbered in CSV order, so both loaders build the same nodes in the same order (the scheduler fills nodes in that order) and a run gives the same results with either.


## Copyright and License
Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY and the University of Glasgow

Original Authors: Dwayne Spiteri and Gordon Stewart.

All code in the src/ directory and subsequent subdirectory structure is 
licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

## Contributions
If you would like to contribute please see [CONTRIBUTIONS.md](CONTRIBUTIONS.md).


## Acknowledgements
The measurements used here to catagorise the different types of server come from running the [HEPScore23 benchmark](https://w3.hepix.org/benchmarking/how_to_run_HS23.html) on compute nodes.  For the server examples used in ORACLE-D these were taken by **Emanuele Simili** at the University of Glasgow in February 2024 and **Jan Hartmann** at DESY in May of 2025.

The carbon intensity data for the UK is taken from the [UK National Grid ESO](https://www.nationalgrideso.com/data-portal/national-carbon-intensity-forecast/national_carbon_intensity_forecast) interpolated to fill in gaps in the data and can be downloaded from [here](https://www.nationalgrideso.com/data-portal/national-carbon-intensity-forecast/national_carbon_intensity_forecast) and for Germany is taken from [Agorameter](https://www.agora-energiewende.de/daten-tools/agorameter) and [Green Grid Compass](https://www.greengrid-compass.eu/).

Parts of the testing suite were written with the help of codex.

This code was partially written for the RF2.0 project that has received funding from the European Union’s Horizon Europe research and innovation programme under grant agreement No. 101131850 and from the Swiss State Secretariat for Education Research and Innovation (SERI). 

## Contributors ✨

Thanks goes to these wonderful people ([emoji key](https://allcontributors.org/en/reference/emoji-key/)):

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/hkumar6"><img src="https://avatars.githubusercontent.com/u/3909413?v=4&size=100" width="100px" height="100px" alt="Harsha"/><br /><sub><b>Harsha</b></sub></a><br /><a href="https://github.com/DESY-IT-RS/ORACLE-D/commits?author=hkumar6" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/KKockler"><img src="https://avatars.githubusercontent.com/u/150271640?v=4&size=100" width="100px" height="100px" alt="Konrad Kockler"/><br /><sub><b>Konrad Kockler</b></sub></a><br /><a href="https://github.com/DESY-IT-RS/ORACLE-D/commits?author=KKockler" title="Tests">⚠️</a> <a href="https://github.com/DESY-IT-RS/ORACLE-D/commits?author=KKockler" title="Code">💻</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/Spitfire-Frozone"><img src="https://avatars.githubusercontent.com/u/32444233?v=4&size=100" width="100px" height="100px" alt="Dwayne I.P.L. Spiteri"/><br /><sub><b>Dwayne I.P.L. Spiteri</b></sub></a><br /><a href="https://github.com/DESY-IT-RS/ORACLE-D/commits?author=Spitfire-Frozone" title="Documentation">📖</a> <a href="#infra-Spitfire-Frozone" title="Infrastructure (Hosting, Build-Tools, etc)">🚇</a> <a href="https://github.com/DESY-IT-RS/ORACLE-D/commits?author=Spitfire-Frozone" title="Code">💻</a></td>
    </tr>
  </tbody>
</table>

<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->

<!-- ALL-CONTRIBUTORS-LIST:END -->

This project follows the [all-contributors](https://github.com/all-contributors/all-contributors) specification. Contributions of any kind welcome!