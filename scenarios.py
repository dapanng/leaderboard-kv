#!/usr/bin/env python3
"""Scenario registry: one independent file per topic, in lecture-slide order."""
from scen_cas_race import scenario_cas_race
from scen_clock_rollback import scenario_clock_rollback
from scen_delayed_reorder import scenario_delayed_reorder
from scen_hot_key import scenario_hot_key
from scen_lost_ack import scenario_lost_ack
from scen_migration_crash import scenario_migration_crash
from scen_partition_dup import scenario_partition_dup
from scen_replica_crash import scenario_replica_crash
from scen_restart_memory_loss import scenario_restart_memory_loss

SCENARIOS = {
    "replica_crash": scenario_replica_crash,
    "partition_dup": scenario_partition_dup,
    "delayed_reorder": scenario_delayed_reorder,
    "restart_memory_loss": scenario_restart_memory_loss,
    "migration_crash": scenario_migration_crash,
    "hot_key": scenario_hot_key,
    "cas_race": scenario_cas_race,
    "clock_rollback": scenario_clock_rollback,
    "lost_ack": scenario_lost_ack,
}
