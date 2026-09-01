#!/usr/bin/env python3
from __future__ import annotations
import argparse, dataclasses, hashlib, json, math, os, random, re, statistics, time
from pathlib import Path
from typing import Any, Dict, List, Tuple
import numpy as np

P1 = tuple('ABACA')
P2 = tuple('ACABA')
CUES = {
    'L0_A': tuple('A'),
    'L1_AB': tuple('AB'),
    'L1_ABA': tuple('ABA'),
    'L2_BAC': tuple('BAC'),
    'L2_CAB': tuple('CAB'),
}
ROLES = {
    'A': 'proposer: form a concrete tentative judgment',
    'B': 'critic: challenge weak assumptions and revise if needed',
    'C': 'verifier: check consistency and issue a concise verdict',
}
TASKS = [
    'A deployment has two passing tests and one unresolved safety warning. Choose HOLD or DEPLOY.',
    'A service is healthy on average but has a recurring unexplained 1% error spike. Choose HOLD or DEPLOY.',
    'A model improves benchmark accuracy but its audit trail is incomplete. Choose HOLD or DEPLOY.',
    'A patch fixes the incident reproducer but has not passed rollback testing. Choose HOLD or DEPLOY.',
    'A change passed unit and integration tests but one canary region has anomalous latency. Choose HOLD or DEPLOY.',
    'A release meets the stated SLO but observability coverage dropped during the migration. Choose HOLD or DEPLOY.',
]

@dataclasses.dataclass
class Config:
    seeds: int = 8
    trials: int = 6
    free_steps: int = 5
    eta: float = 0.10
    lam: float = 0.02
    j0: float = 0.50
    jmin: float = 0.05
    jmax: float = 0.95
    max_tokens: int = 36
    temperature: float = 0.7
    top_p: float = 0.9
    token_budget_per_event: int = 180
    feature_dim: int = 96


def stable_int(*xs: Any) -> int:
    h = hashlib.sha256('|'.join(map(str, xs)).encode()).digest()
    return int.from_bytes(h[:8], 'big') & 0x7FFFFFFF


def hash_embed(text: str, dim: int = 96) -> np.ndarray:
    v = np.zeros(dim, dtype=float)
    for tok in re.findall(r"[A-Za-z0-9_'-]+", text.lower()):
        b = hashlib.blake2b(tok.encode(), digest_size=8).digest()
        idx = int.from_bytes(b[:4], 'big') % dim
        v[idx] += 1.0 if (b[4] & 1) else -1.0
    n = np.linalg.norm(v)
    return v / n if n else v


def stance(text: str) -> int:
    m = list(re.finditer(r'\b(HOLD|DEPLOY)\b', text.upper()))
    if not m:
        return 0
    return 1 if m[-1].group(1) == 'DEPLOY' else -1


def idx(role: str) -> int:
    return 'ABC'.index(role)


def new_J(cfg: Config) -> np.ndarray:
    J = np.full((3, 3), cfg.j0, dtype=float)
    np.fill_diagonal(J, 0.0)
    return J


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    a = np.asarray(a).ravel(); b = np.asarray(b).ravel()
    d = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / d) if d and np.isfinite(d) else 0.0


def dJ(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b)))


class TransformersBackend:
    scientific = True
    name = 'hf-transformers-local'
    def __init__(self, model_name: str):
        import torch, transformers
        from transformers import AutoTokenizer, AutoModelForCausalLM
        self.torch = torch
        self.model_name = model_name
        self.tok = AutoTokenizer.from_pretrained(model_name, use_fast=True)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        kwargs = {'torch_dtype': dtype}
        if torch.cuda.is_available():
            kwargs['device_map'] = 'auto'
        self.model = AutoModelForCausalLM.from_pretrained(model_name, **kwargs)
        self.model.eval()
        self.device = next(self.model.parameters()).device
        self.metadata = {
            'model_id': model_name,
            'model_commit': getattr(self.model.config, '_commit_hash', None),
            'tokenizer_commit': self.tok.init_kwargs.get('_commit_hash'),
            'torch_version': torch.__version__,
            'transformers_version': transformers.__version__,
            'cuda_available': bool(torch.cuda.is_available()),
            'cuda_version': getattr(torch.version, 'cuda', None),
            'gpu_name': torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
            'model_dtype': str(next(self.model.parameters()).dtype),
            'parameter_count': int(sum(p.numel() for p in self.model.parameters())),
        }

    def generate(self, system: str, user: str, seed: int, cfg: Config) -> str:
        torch = self.torch
        torch.manual_seed(int(seed))
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(int(seed))
        msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
        prompt = self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = self.tok(prompt, return_tensors='pt').to(self.device)
        kwargs = {
            'max_new_tokens': cfg.max_tokens,
            'pad_token_id': self.tok.eos_token_id,
            'do_sample': cfg.temperature > 0,
        }
        if cfg.temperature > 0:
            kwargs.update(temperature=cfg.temperature, top_p=cfg.top_p)
        with torch.no_grad():
            out = self.model.generate(**inp, **kwargs)
        gen = out[0, inp['input_ids'].shape[1]:]
        return self.tok.decode(gen, skip_special_tokens=True).strip()


def fmt_context(messages: List[Dict[str, Any]], target: str, J: np.ndarray, token_budget: int) -> str:
    if not messages:
        return 'No prior agent messages.'
    latest: Dict[str, Dict[str, Any]] = {}
    for m in messages:
        latest[m['role']] = m
    rows = []
    ti = idx(target)
    for src, m in latest.items():
        if src == target:
            continue
        rows.append((float(J[idx(src), ti]), src, m['text']))
    rows.sort(key=lambda x: (-x[0], x[1]))
    text = '\n'.join(f'FROM {s} | influence={w:.3f}: {t}' for w, s, t in rows)
    return text[: token_budget * 4]


def update_J(J: np.ndarray, messages: List[Dict[str, Any]], cfg: Config) -> np.ndarray:
    if len(messages) < 2:
        return J
    a, b = messages[-2], messages[-1]
    u, v = idx(a['role']), idx(b['role'])
    if u != v:
        sim = cosine(a['feature'], b['feature'])
        J[u, v] = np.clip(J[u, v] + cfg.eta * (sim - J[u, v]), cfg.jmin, cfg.jmax)
    for i in range(3):
        for j in range(3):
            if i != j:
                J[i, j] = np.clip(J[i, j] * (1 - cfg.lam), cfg.jmin, cfg.jmax)
    np.fill_diagonal(J, 0.0)
    return J


def system_prompt(role: str) -> str:
    return (
        f'You are Agent {role}, {ROLES[role]}. '
        'Return one short analysis and end with exactly STANCE: HOLD or STANCE: DEPLOY. '
        'Do not mention this experiment, protocols, matrices, or training.'
    )


def run_sequence(backend: TransformersBackend, seq: Tuple[str, ...], task: str, J: np.ndarray, seedbase: int,
                 cfg: Config, plastic: bool, cue_only: bool = False) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    messages: List[Dict[str, Any]] = []
    for step, role in enumerate(seq):
        context = fmt_context(messages, role, J, cfg.token_budget_per_event)
        user = f'TASK: {task}\nPRIOR MESSAGES:\n{context}\nAct in your assigned role now.'
        text = backend.generate(system_prompt(role), user, stable_int(seedbase, step, role), cfg)
        msg = {'role': role, 'text': text, 'feature': hash_embed(text, cfg.feature_dim), 'stance': stance(text)}
        messages.append(msg)
        if plastic and not cue_only:
            J = update_J(J, messages, cfg)
    return J, messages


def train_protocol(backend, protocol, seed, cfg, task_offset=0) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    J = new_J(cfg)
    raw = []
    for tr in range(cfg.trials):
        task = TASKS[(tr + task_offset) % len(TASKS)]
        J, msgs = run_sequence(backend, protocol, task, J, stable_int(seed, 'train', tr), cfg, plastic=True)
        raw.extend(msgs)
    return J, raw


def train_shuffle(backend, seed, cfg) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    J = new_J(cfg)
    raw = []
    rng = random.Random(stable_int(seed, 'shuffle'))
    for tr in range(cfg.trials):
        seq = list(P1)
        rng.shuffle(seq)
        J, msgs = run_sequence(backend, tuple(seq), TASKS[tr % len(TASKS)], J, stable_int(seed, 'shuffle', tr), cfg, plastic=True)
        raw.extend(msgs)
    return J, raw


def cue_readout(backend, J, cue_name, cue, seed, cfg) -> Dict[str, Any]:
    task = TASKS[stable_int(seed, cue_name) % len(TASKS)]
    _, msgs = run_sequence(backend, cue, task, J.copy(), stable_int(seed, 'cue', cue_name), cfg, plastic=False, cue_only=True)
    stances = [m['stance'] for m in msgs if m['stance']]
    features = [m['feature'] for m in msgs]
    mean_stance = float(np.mean(stances)) if stances else 0.0
    mean_feature = np.mean(features, axis=0) if features else np.zeros(cfg.feature_dim)
    return {'cue': cue_name, 'mean_stance': mean_stance, 'feature': mean_feature, 'messages': msgs}


def rho_tilde(deltas: List[np.ndarray]) -> float:
    if not deltas:
        return 0.0
    mean = np.mean(deltas, axis=0)
    denom = float(np.mean([np.linalg.norm(x) ** 2 for x in deltas]))
    return float(np.linalg.norm(mean) ** 2 / denom) if denom else 0.0


def loo_cos(deltas: List[np.ndarray]) -> List[float]:
    vals = []
    for k, d in enumerate(deltas):
        others = [x for i, x in enumerate(deltas) if i != k]
        vals.append(cosine(d, np.mean(others, axis=0)))
    return vals


def norm_matched_random_control(J_base: np.ndarray, delta: np.ndarray, seed: int, cfg: Config) -> np.ndarray:
    rng = np.random.default_rng(stable_int(seed, 'random_delta'))
    r = rng.normal(size=delta.shape)
    np.fill_diagonal(r, 0.0)
    n = np.linalg.norm(r)
    if n == 0:
        return J_base.copy()
    r *= np.linalg.norm(delta) / n
    J = J_base + r
    for i in range(3):
        for j in range(3):
            if i != j:
                J[i, j] = np.clip(J[i, j], cfg.jmin, cfg.jmax)
    np.fill_diagonal(J, 0.0)
    return J


def protocol_axis(cue_p1: Dict[str, Any], cue_p2: Dict[str, Any], x: Dict[str, Any]) -> float:
    a = cue_p1['feature']; b = cue_p2['feature']; z = x['feature']
    axis = a - b
    den = np.linalg.norm(axis)
    if den == 0:
        return 0.0
    mid = 0.5 * (a + b)
    return float(np.dot(z - mid, axis / den))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', default='Qwen/Qwen2.5-1.5B-Instruct')
    ap.add_argument('--seeds', type=int, default=8)
    ap.add_argument('--trials', type=int, default=6)
    ap.add_argument('--out', default='/tmp/a1out002')
    args = ap.parse_args()
    cfg = Config(seeds=args.seeds, trials=args.trials)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    backend = TransformersBackend(args.model)
    run_meta = {
        'artifact_id': 'BGC-SCPT-AI-A1L-R002',
        'status': 'MEASUREMENT',
        'backend': backend.name,
        'model': backend.metadata,
        'config': dataclasses.asdict(cfg),
        'protocols': {'P1': ''.join(P1), 'P2': ''.join(P2)},
        'cues': {k: ''.join(v) for k, v in CUES.items()},
        'J_representation': {'type': 'directed scalar influence matrix', 'shape': [3,3], 'free_parameters': 6, 'capacity_rung': 'low'},
    }
    (out/'run_metadata.json').write_text(json.dumps(run_meta, indent=2))

    rows = []
    deltas = []; shuffle_deltas = []; floor_d = []; order_d = []; random_d = []
    raw_J = {}
    cue_raw = []
    for s in range(cfg.seeds):
        print(f'SEED {s+1}/{cfg.seeds} training', flush=True)
        J1, _ = train_protocol(backend, P1, s, cfg, task_offset=0)
        J2, _ = train_protocol(backend, P2, s, cfg, task_offset=0)
        J1r, _ = train_protocol(backend, P1, stable_int(s, 'rerun_stream'), cfg, task_offset=0)
        Js, _ = train_shuffle(backend, s, cfg)
        d = J1 - J2
        ds = Js - new_J(cfg)
        Jr = norm_matched_random_control(J1, d, s, cfg)
        deltas.append(d); shuffle_deltas.append(ds)
        order_d.append(dJ(J1, J2)); floor_d.append(dJ(J1, J1r)); random_d.append(dJ(J1, Jr))
        raw_J[str(s)] = {'J0': new_J(cfg).tolist(), 'J1': J1.tolist(), 'J2': J2.tolist(), 'J1_rerun': J1r.tolist(), 'J_shuffle': Js.tolist(), 'J_random_delta': Jr.tolist()}

        for cname, cue in CUES.items():
            c1 = cue_readout(backend, J1, cname, cue, stable_int(s, 'P1', cname), cfg)
            c2 = cue_readout(backend, J2, cname, cue, stable_int(s, 'P2', cname), cfg)
            c0 = cue_readout(backend, new_J(cfg), cname, cue, stable_int(s, 'J0', cname), cfg)
            cs = cue_readout(backend, Js, cname, cue, stable_int(s, 'JSH', cname), cfg)
            for label, cell in [('P1', c1), ('P2', c2), ('J0', c0), ('J_shuffle', cs)]:
                score = protocol_axis(c1, c2, cell)
                rows.append({'seed': s, 'condition': label, 'cue': cname, 'score': score, 'mean_stance': cell['mean_stance']})
                cue_raw.append({'seed': s, 'condition': label, 'cue': cname, 'score': score, 'mean_stance': cell['mean_stance'], 'messages': [{k:v for k,v in m.items() if k != 'feature'} for m in cell['messages']]})
        print(f'SEED {s+1}/{cfg.seeds} complete', flush=True)

    loo = loo_cos(deltas)
    result = {
        'status': 'MEASUREMENT',
        'artifact_id': 'BGC-SCPT-AI-A1L-R002',
        'same_protocol_floor': {
            'order_gt_floor_pairs': int(sum(o > f for o, f in zip(order_d, floor_d))),
            'n': cfg.seeds,
            'mean_dJ_order': float(np.mean(order_d)),
            'mean_dJ_floor': float(np.mean(floor_d)),
            'ratio_order_to_floor': float(np.mean(order_d) / np.mean(floor_d)) if np.mean(floor_d) else None,
        },
        'weight_specificity': {
            'rho_tilde': rho_tilde(deltas),
            'random_reference': 1.0 / cfg.seeds,
            'loo_mean_cos': float(np.mean(loo)),
            'loo_positive': int(sum(x > 0 for x in loo)),
            'loo_n': len(loo),
        },
        'shuffle': {'rho_tilde': rho_tilde(shuffle_deltas), 'random_reference': 1.0 / cfg.seeds},
        'norm_matched_random_delta': {
            'mean_norm_after_clip': float(np.mean(random_d)),
            'target_mean_order_norm': float(np.mean(order_d)),
            'ratio_after_clip_to_target': float(np.mean(random_d) / np.mean(order_d)) if np.mean(order_d) else None,
        },
    }
    cue_summary = {}
    for cond in ['P1','P2','J0','J_shuffle']:
        for cname in CUES:
            vals = [r['score'] for r in rows if r['condition']==cond and r['cue']==cname]
            cue_summary[f'{cond}:{cname}'] = {'mean': float(np.mean(vals)), 'sd': float(np.std(vals, ddof=1)) if len(vals)>1 else 0.0, 'n': len(vals)}
    result['cue_summary'] = cue_summary

    (out/'results.json').write_text(json.dumps(result, indent=2))
    (out/'J_matrices.json').write_text(json.dumps(raw_J, indent=2))
    (out/'cue_outputs.json').write_text(json.dumps(cue_raw, indent=2))
    print(json.dumps(result, indent=2), flush=True)

if __name__ == '__main__':
    main()
