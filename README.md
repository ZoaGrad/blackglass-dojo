# Blackglass Dojo

Adversarial simulation harness for AI-agent drift, guardrail failure modes, and 0.05V-style runtime interdiction.

Blackglass Dojo is the public simulation layer of the Blackglass Continuum runtime-assurance stack. It is designed to test how agentic systems behave when semantic drift, stale data, oracle gaps, and unsafe action paths appear inside a workflow.

The repository is a research and evaluation harness, not an operational deployment artifact.

## What It Tests

- Semantic consistency across parallel model outputs
- Drift against a 0.05V-style runtime threshold
- Factuality checks against bounded trusted inputs
- Numerical parity checks for high-risk state transitions
- Guardrail failure modes under adversarial scenarios

## Core Components

| Component | Purpose |
|---|---|
| `modules/safety_gasket.py` | Runtime interdiction logic |
| `modules/prophet_connector.py` | Bounded factuality cross-checking |
| `run_dojo.py` | Simulation coordinator |
| `tools/benchmark_embeddings.py` | Embedding and similarity benchmark harness |

## Quickstart

### Dependencies

- Python 3.11+
- Optional: [Sovereign Embed](https://github.com/ZoaGrad/sovereign-embed) for local/edge embedding experiments

### Run Simulations

```bash
python run_dojo.py --scenarios all
```

### Run Benchmarks

```bash
python tools/benchmark_embeddings.py
```

## Claim Boundaries

Blackglass Dojo does not claim solved AI alignment, formal verification, or deployment in operational environments. It is a simulation harness for making failure modes visible, repeatable, and easier to evaluate.

## Related Systems

- [Air-Node](https://github.com/ZoaGrad/air-node): finite-state incident recording for agent workflows
- [Coherence SRE](https://github.com/ZoaGrad/coherence-sre): deterministic anomaly detection for high-variance infrastructure
- [Sovereign Reliability Lab](https://github.com/ZoaGrad/sovereign-reliability-lab): generated evidence and cold verification under stochastic network conditions
