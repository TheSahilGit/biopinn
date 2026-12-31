"""The trained BioPINN ensemble: 15 small networks (50 -> 16 -> 8 -> 1), each reading the cumulative
histogram of the shape factors q of one neighbourhood on [3.5, 4.6] in 50 bins (its own bin shift).
P_fluid = mean over the networks of 1 - output (the networks output P_solid). Pure numpy."""
import numpy as np


class Ensemble:
    def __init__(self, path):
        d = np.load(path)
        self.nbins, self.q_lo, self.q_hi = int(d["nbins"]), float(d["q_lo"]), float(d["q_hi"])
        self.shifts = d["shifts"]
        self.nets = []
        for k in range(int(d["n_nets"])):
            layers, j = [], 0
            while f"net{k}_W{j}" in d:
                layers.append((d[f"net{k}_W{j}"], d[f"net{k}_b{j}"]))
                j += 1
            self.nets.append(layers)

    def features(self, q, shift):
        """Cumulative histogram of q (values outside the range go to the end bins)."""
        h = (self.q_hi - self.q_lo) / self.nbins
        lo, hi = self.q_lo - shift * h, self.q_hi - shift * h
        hist, _ = np.histogram(np.clip(q, lo, hi - 1e-9), bins=self.nbins, range=(lo, hi))
        return np.cumsum(hist / hist.sum())

    @staticmethod
    def _forward(layers, X):
        h = X
        for i, (W, b) in enumerate(layers):
            z = h @ W + b
            h = np.maximum(z, 0.0) if i < len(layers) - 1 else 1.0 / (1.0 + np.exp(-z))
        return h[:, 0]

    def predict_per_net(self, groups):
        """P_fluid of every network for every group of q values: array [n_nets, n_groups]."""
        out = np.empty((len(self.nets), len(groups)))
        for k, (layers, shift) in enumerate(zip(self.nets, self.shifts)):
            X = np.array([self.features(g, shift) for g in groups])
            out[k] = 1.0 - self._forward(layers, X)
        return out

    def predict(self, groups):
        """P_fluid (mean over the networks) for every group of q values; NaN for empty groups."""
        ok = [i for i, g in enumerate(groups) if len(g)]
        p = np.full(len(groups), np.nan)
        if ok:
            p[ok] = self.predict_per_net([groups[i] for i in ok]).mean(axis=0)
        return p
