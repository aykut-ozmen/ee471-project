"""How close a solution is to voltage collapse, from the Jacobian.

    smallest_singular_value(J)    sigma_min and its right singular vector
    voltage_stability(result)     both for a converged result, with the critical buses

At the largest possible load (the nose of the PV curve) the Jacobian becomes singular, so its
smallest singular value sigma_min goes to zero there. The right singular vector is the direction
in which the voltages move most easily. Its largest voltage entries point to the critical buses.
"""

from dataclasses import dataclass

import numpy as np
from scipy.sparse.linalg import LinearOperator, eigsh, splu

from solver import jacobian_pattern, jacobian_sparse, power_injections


@dataclass
class Stability:
    sigma_min: float
    critical: list           # [(bus name, weight)], the weakest bus first; the largest weight is 1
    normal_branch: bool      # False: a solution on the lower part of the PV curve


def smallest_singular_value(J, lu=None):
    """(sigma_min, right singular vector) of a sparse matrix.

    The singular values of J are the square roots of the eigenvalues of J^T J. The smallest one of
    J^T J is the largest one of its inverse, J^-1 J^-T, which the LU factors can be multiplied with
    without working out the inverse. So this stays fast for large networks.
    """
    n = J.shape[0]
    if n <= 3:                                           # too small for eigsh
        _, s, vt = np.linalg.svd(J.toarray())
        return float(s[-1]), vt[-1]
    lu = splu(J) if lu is None else lu
    inverse = LinearOperator((n, n), matvec=lambda x: lu.solve(lu.solve(x, trans="T")), dtype=float)
    value, vector = eigsh(inverse, k=1, which="LM", v0=np.ones(n))
    return float(1 / np.sqrt(value[0])), vector[:, 0]


def determinant_sign(lu):
    """+1 or -1: the sign of det(J), from its LU factors.

    Without load it is +1. It can change only where J is singular, at the nose. So -1 means that
    the solution is on the other side of the nose, on the lower part of the PV curve.
    """
    def parity(order):                                   # -1 for an odd number of row exchanges
        sign, seen = 1, np.zeros(len(order), dtype=bool)
        for start in range(len(order)):
            length = 0
            while not seen[start]:
                seen[start] = True
                start = order[start]
                length += 1
            if length and length % 2 == 0:
                sign = -sign
        return sign
    negative = np.count_nonzero(lu.U.diagonal() < 0)
    return parity(lu.perm_r) * parity(lu.perm_c) * (-1 if negative % 2 else 1)


def solution_jacobian(net):
    """The Jacobian at a solution, and the buses its rows belong to: (J, non_slack, pq)."""
    non_slack = [k for k, t in enumerate(net.bus_type) if t != "slack"]
    pq = [k for k, t in enumerate(net.bus_type) if t == "pq"]
    P_calc, Q_calc = power_injections(net.Ybus, net.V_mag, net.V_ang)
    J = jacobian_sparse(jacobian_pattern(net.Ybus, non_slack, pq), net.V_mag, net.V_ang, P_calc, Q_calc)
    return J, non_slack, pq


def on_lower_branch(net):
    """True if a solution is on the lower part of the PV curve. net: engine.SolvedNetwork."""
    return lower_branch(net.Ybus, net.bus_type, net.V_mag, net.V_ang)


def lower_branch(Ybus, bus_type, V_mag, V_ang):
    """The same for a solution given by its Ybus, bus types (at the end of the solve) and voltages."""
    non_slack = [k for k, t in enumerate(bus_type) if t != "slack"]
    if not non_slack:
        return False
    pq = [k for k, t in enumerate(bus_type) if t == "pq"]
    P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
    J = jacobian_sparse(jacobian_pattern(Ybus, non_slack, pq), V_mag, V_ang, P_calc, Q_calc)
    try:
        return determinant_sign(splu(J)) < 0
    except RuntimeError:                                 # "Factor is exactly singular": at the nose
        return False


def voltage_stability(result, shown=5):
    """sigma_min, the critical buses and the branch of the PV curve, for a converged result.
    None if every bus holds its voltage and angle, or if J is exactly singular."""
    net = result.network
    J, non_slack, pq = solution_jacobian(net)
    if not non_slack:
        return None
    try:
        lu = splu(J)
    except RuntimeError:                                 # "Factor is exactly singular"
        return None
    sigma, vector = smallest_singular_value(J, lu)

    weights = np.abs(vector[len(non_slack):])            # the |V| entries
    critical = []
    if len(pq) and weights.max() > 0:
        weights = weights / weights.max()
        critical = [(result.bus_names[net.on[pq[a]]], float(weights[a])) for a in np.argsort(-weights)[:shown]]
    return Stability(sigma, critical, determinant_sign(lu) > 0)


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from engine import run_power_flow

    # Compare with numpy's full singular value decomposition and determinant.
    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        r = run_power_flow(load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json"))
        s, J = voltage_stability(r), solution_jacobian(r.network)[0].toarray()
        print(f"{case}: sigma_min {s.sigma_min:.6f} (numpy {np.linalg.svd(J, compute_uv=False)[-1]:.6f}), "
              f"determinant positive: {s.normal_branch} (numpy {np.linalg.slogdet(J)[0] > 0}), "
              f"critical: {', '.join(f'{bus} ({w:.2f})' for bus, w in s.critical)}")
