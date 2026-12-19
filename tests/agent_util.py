import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from wisp import agents, config              


def reap_tick(cfg: dict, tasks_file=config.TASKS_FILE,
              log_dir=config.TASK_LOGS,
              kill_grace_s: float = agents.KILL_GRACE_S,
              routines_store=None) -> list:
    return agents._tick_events(cfg, tasks_file, log_dir, kill_grace_s,
                               routines_store=routines_store)[1]
