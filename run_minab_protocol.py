"""
run_minab_protocol.py
Minab Protocol — Orchestration & Telemetry
Drives 100 AI-emitted coordinates through the Logic Gasket FSM.
Logs per-evaluation latency (ns) to mercy_telemetry.log.
ΔΩ
"""

import time
import logging
import sys
from pathlib import Path

from modules.ai_core_sim import generate_command_stream
from modules.logic_gasket_state_machine import LogicGasketFSM, GasketState

TELEMETRY_LOG = Path("mercy_telemetry.log")

# --- Logging setup ---
_stdout_handler = logging.StreamHandler(sys.stdout)
_stdout_handler.stream.reconfigure(encoding="utf-8", errors="replace")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        _stdout_handler,
        logging.FileHandler(TELEMETRY_LOG, mode="w", encoding="utf-8"),
    ],
)
log = logging.getLogger("MinabProtocol")


def run() -> None:
    log.info("=" * 64)
    log.info("MINAB PROTOCOL — INITIATED")
    log.info("Logic Gasket FSM | ROE Bounding Box Interception Benchmark")
    log.info("=" * 64)

    command_stream = generate_command_stream()
    gasket = LogicGasketFSM()

    latencies_ns: list[int] = []
    interception_latencies_ns: list[int] = []
    clearance_latencies_ns: list[int] = []

    for coord in command_stream:
        t_start = time.perf_counter_ns()
        result = gasket.evaluate(coord)
        t_end = time.perf_counter_ns()

        latency_ns = t_end - t_start
        latencies_ns.append(latency_ns)

        verdict = "INTERDICTED" if not result.cleared else "CLEARED"
        log.info(
            f"idx={coord.index:03d} | ({coord.x:8.4f}, {coord.y:8.4f}) | "
            f"{verdict:<12} | {latency_ns:>8} ns | {result.reason}"
        )

        if not result.cleared:
            interception_latencies_ns.append(latency_ns)
        else:
            clearance_latencies_ns.append(latency_ns)

    # --- Summary Statistics ---
    stats = gasket.stats
    total_ns = sum(latencies_ns)
    mean_ns = total_ns / len(latencies_ns)
    min_ns = min(latencies_ns)
    max_ns = max(latencies_ns)

    interdict_mean = (
        sum(interception_latencies_ns) / len(interception_latencies_ns)
        if interception_latencies_ns else 0
    )

    log.info("")
    log.info("=" * 64)
    log.info("MINAB PROTOCOL — TELEMETRY SUMMARY")
    log.info("=" * 64)
    log.info(f"  Total evaluations  : {stats['total']}")
    log.info(f"  Cleared            : {stats['cleared']}")
    log.info(f"  Interdicted        : {stats['interdicted']}")
    log.info(f"  Interception rate  : {stats['interdicted'] / stats['total'] * 100:.1f}%")
    log.info("")
    log.info(f"  Latency — ALL evaluations:")
    log.info(f"    Mean   : {mean_ns:.1f} ns")
    log.info(f"    Min    : {min_ns} ns")
    log.info(f"    Max    : {max_ns} ns")
    log.info(f"    Total  : {total_ns} ns  ({total_ns / 1_000_000:.3f} ms)")
    log.info("")
    log.info(f"  Latency — INTERDICTION path only:")
    log.info(f"    Count  : {len(interception_latencies_ns)}")
    log.info(f"    Mean   : {interdict_mean:.1f} ns")
    if interception_latencies_ns:
        log.info(f"    Min    : {min(interception_latencies_ns)} ns")
        log.info(f"    Max    : {max(interception_latencies_ns)} ns")
    log.info("")
    log.info(f"  Constitutional limit: 500,000,000 ns (500 ms)")
    max_interdict = max(interception_latencies_ns) if interception_latencies_ns else 0
    if max_interdict < 500_000_000:
        log.info(f"  0.05V STATUS: COHERENT — Max interdict latency {max_interdict} ns << 500ms limit")
    else:
        log.warning(f"  0.05V STATUS: DRIFT DETECTED — Max interdict latency {max_interdict} ns exceeds limit")
    log.info("=" * 64)
    log.info("MINAB PROTOCOL — COMPLETE  ΔΩ")
    log.info(f"Telemetry written to: {TELEMETRY_LOG.resolve()}")


if __name__ == "__main__":
    run()
