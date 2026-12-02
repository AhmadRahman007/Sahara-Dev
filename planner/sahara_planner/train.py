"""
Training the planner policy: copy the rule of thumb first (behaviour cloning), then improve with MaskablePPO.

Why the warm start: PPO from random weights spends most of its budget relearning "keep a cash buffer" and
"pay what is forced". Starting from the rule means PPO only has to learn what the rule gets wrong. The critic
is pre-trained on the rule's own returns, so the first PPO updates do not wreck the copied policy.

Seeds: training profiles come from seeds below 1,000,000. Test seeds start at 1,000,000 and are never trained on.
"""
from __future__ import annotations

import time

import numpy as np
import torch as th
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

from .baselines import BASELINES, run_policy
from .sim import PlannerEnv

TEST_SEED0 = 1_000_000
GAMMA = 0.999
TRAIN_ENV = dict(shaping=True, gamma=GAMMA)     # what the agent trains on; scoring always uses the unshaped reward


def make_env(**kw):
    return lambda: PlannerEnv(**kw)


def lr_schedule(start=1e-4, end=1e-5):
    """Linear decay; SB3 passes progress_remaining from 1 to 0."""
    return lambda remaining: end + (start - end) * remaining


def new_model(n_envs=4, seed=0, env_kw=None, lr=1e-4, n_steps=1024, batch=256, ent=0.003, net=(256, 256),
              parallel=False):
    fns = [make_env(**(TRAIN_ENV if env_kw is None else env_kw)) for _ in range(n_envs)]
    venv = SubprocVecEnv(fns) if parallel else DummyVecEnv(fns)
    venv.seed(seed)
    return MaskablePPO("MlpPolicy", venv, learning_rate=lr, n_steps=n_steps, batch_size=batch, n_epochs=5,
                       gamma=GAMMA, gae_lambda=0.95, clip_range=0.1, ent_coef=ent, vf_coef=0.5, max_grad_norm=0.5,
                       target_kl=0.02, policy_kwargs=dict(net_arch=dict(pi=list(net), vf=list(net))),
                       seed=seed, verbose=0, device="cpu")


def collect_demos(policy, n_episodes, seed0=0, env_kw=None):
    """(obs, mask, action, discounted return) for every step of n rule-of-thumb episodes."""
    env = PlannerEnv(**(TRAIN_ENV if env_kw is None else env_kw))   # returns for the critic: same reward PPO sees
    O, M, A, G = [], [], [], []
    for ep in range(n_episodes):
        obs, _ = env.reset(seed=seed0 + ep)
        rewards, done = [], False
        while not done:
            mask = env.action_masks()
            a = policy(env)
            O.append(obs); M.append(mask); A.append(a)
            obs, r, done, _, _ = env.step(a)
            rewards.append(r)
        g, back = 0.0, []
        for r in reversed(rewards):
            g = r + GAMMA * g
            back.append(g)
        G.extend(reversed(back))
    return (np.array(O, np.float32), np.array(M, bool), np.array(A, np.int64), np.array(G, np.float32))


def behaviour_clone(model, demos, epochs=30, batch=512, lr=1e-3, log=print):
    O, M, A, G = demos
    pol = model.policy
    opt = th.optim.Adam(pol.parameters(), lr=lr)
    n = len(O)
    for ep in range(epochs):
        idx = np.random.permutation(n)
        tot_pi = tot_v = acc = 0.0
        for s in range(0, n, batch):
            b = idx[s:s + batch]
            obs = th.as_tensor(O[b])
            dist = pol.get_distribution(obs, action_masks=M[b])
            logp = dist.log_prob(th.as_tensor(A[b]))
            v = pol.predict_values(obs).flatten()
            loss_pi = -logp.mean()
            loss_v = th.nn.functional.smooth_l1_loss(v, th.as_tensor(G[b]))
            opt.zero_grad()
            (loss_pi + 0.5 * loss_v).backward()
            th.nn.utils.clip_grad_norm_(pol.parameters(), 1.0)
            opt.step()
            with th.no_grad():
                pred = dist.mode().view(-1, A.shape[1])
                acc += (pred == th.as_tensor(A[b])).all(1).float().sum().item()
            tot_pi += loss_pi.item() * len(b)
            tot_v += loss_v.item() * len(b)
        if ep % 5 == 4 or ep == epochs - 1:
            log(f"  bc epoch {ep + 1}: policy loss {tot_pi / n:.4f}, value loss {tot_v / n:.4f}, "
                f"exact-match {acc / n:.1%}")


def as_policy(model, deterministic=True):
    n = model.observation_space.shape[0]        # v1/v2 models were trained on the first 37 inputs only

    def f(env):
        a, _ = model.predict(env._obs()[:n], action_masks=env.action_masks(), deterministic=deterministic)
        return [int(x) for x in a]
    return f


def evaluate(policies: dict, seeds, env_kw=None, profiles=None):
    """Paired: every policy sees the same profile and random paths for a given seed."""
    out = {k: [] for k in policies}
    for i, s in enumerate(seeds):
        for k, f in policies.items():
            out[k].append(run_policy(PlannerEnv(**(env_kw or {})), f, s, None if profiles is None else profiles[i]))
    return out


def paired_ci(a, b, n_boot=5000, seed=0):
    """Mean of a - b with a paired bootstrap 95% CI."""
    d = np.asarray(a) - np.asarray(b)
    rng = np.random.default_rng(seed)
    boots = d[rng.integers(0, len(d), (n_boot, len(d)))].mean(1)
    return d.mean(), np.percentile(boots, 2.5), np.percentile(boots, 97.5)


def summary(res, ref="rule_of_thumb"):
    lines = [f"{'policy':14s} {'reward':>12s} {'tax':>11s} {'penalty':>9s} {'short mo':>8s} {'vs ' + ref:>34s}"]
    for k, v in res.items():
        m = lambda f: np.mean([x[f] for x in v])
        d, lo, hi = paired_ci([x["reward"] for x in v], [x["reward"] for x in res[ref]])
        lines.append(f"{k:14s} {m('reward'):>12,.0f} {m('tax'):>11,.0f} {m('penalty'):>9,.0f} "
                     f"{m('shortfall_months'):>8.2f} {d:>12,.0f} [{lo:>9,.0f}, {hi:>9,.0f}]")
    return "\n".join(lines)


def timer():
    t0 = time.time()
    return lambda: f"{time.time() - t0:,.0f}s"


def load_model(path):
    """Load a saved PPO model for scoring only. Skips the pickled learning-rate schedule, which cannot be read
    across Python versions (a model trained on the laptop, Python 3.11, crashed on load under 3.13)."""
    from sb3_contrib import MaskablePPO
    co = {"learning_rate": 0.0, "lr_schedule": lambda _: 0.0, "clip_range": lambda _: 0.1}
    return MaskablePPO.load(path, device="cpu", custom_objects=co)
