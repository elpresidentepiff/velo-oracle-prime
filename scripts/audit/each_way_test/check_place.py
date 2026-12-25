import itertools, numpy as np
from test_each_way import place_probs
q = np.random.default_rng(3).dirichlet(np.ones(7)); lam, tau = .8, .65
for k in (2, 3, 4):
    brute = np.zeros(7)
    for perm in itertools.permutations(range(7), k):
        p, used = 1.0, []
        for depth, h in enumerate(perm):
            v = q if depth == 0 else q ** (lam if depth == 1 else tau)
            p *= v[h] / (v.sum() - v[used].sum()); used.append(h)
        brute[list(perm)] += p
    fast = place_probs(q, lam, tau, k)
    print(k, "max error", np.abs(brute - fast).max(), "sum", fast.sum())
