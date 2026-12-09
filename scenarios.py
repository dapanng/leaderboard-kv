#!/usr/bin/env python3
"""实验场景注册表：课程要求的 9 个 topic，一一对应。"""
from scen_bench import scenario_hot_key
from scen_consistency import scenario_cas_race, scenario_clock_rollback, scenario_lost_ack
from scen_faults import (scenario_delayed_reorder, scenario_partition_dup,
                         scenario_replica_crash, scenario_restart_memory_loss)
from scen_migration import scenario_migration_crash

SCENARIOS = {
    "replica_crash": scenario_replica_crash,
    "partition_dup": scenario_partition_dup,
    "delayed_reorder": scenario_delayed_reorder,
    "restart_memory_loss": scenario_restart_memory_loss,
    "hot_key": scenario_hot_key,
    "cas_race": scenario_cas_race,
    "clock_rollback": scenario_clock_rollback,
    "lost_ack": scenario_lost_ack,
    "migration_crash": scenario_migration_crash,
}
