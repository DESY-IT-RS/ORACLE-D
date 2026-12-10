# SPDX-License-Identifier: Apache-2.0
# Copyright 2023-2026 Deutsches Elektronen Synchrotron DESY
#                     and the University of Glasgow
# For more information about rights and fair use please refer to src/Main.py.
# For full detailed and legal information please read the LICENSE and NOTICE
#    files in the main directory
# ===========================================================================

from datetime import datetime, timedelta

from util import Logging

logger = Logging.get_logger()


class SimulationTime:
    def __init__(self, time, timestep):
        self._time = time
        self._start_time = time
        self._timestep_seconds = timestep

        self._origin = datetime.now()
        logger.debug(f"Reference origin time: {self._origin}")

    @staticmethod
    def find_hh_segment(dt, instruction="current"):
        nudge = (
            dt + timedelta(seconds=1)
        )  # If we start on the half-hour it counts as starting on the previous, so nudge it forward
        delta = timedelta(minutes=30)
        next_hh_seg = (
            nudge + (datetime.min - nudge) % delta
        )  # finds the half hour segment after a time given in the right format
        if instruction == "next":
            return next_hh_seg
        else:
            return next_hh_seg - delta

    def advance(self):
        self._time += timedelta(seconds=self._timestep_seconds)

    def get_start_datetime(self):  # Get the start datetime input into the simulation
        return self._start_time

    def get_origin_datetime(self):  # Get the real time that the simulation was started.
        return self._origin

    def get_current_datetime(self):
        return self._time

    def get_current_str(self):
        return self._time.strftime("%Y-%m-%d %H:%M")

    def get_timestep(self):
        return self._timestep_seconds
