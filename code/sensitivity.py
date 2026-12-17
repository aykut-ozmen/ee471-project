"""How much the voltages change when a bus injects a little more P or Q.

At a solution, Newton-Raphson's own equation

    J * [d_theta; d_|V|] = [dP; dQ]

holds for any small change, so

    [d_theta; d_|V|] = J^-1 * [dP; dQ].

Each column of J^-1 is the effect of 1 pu more P or Q injected at one bus, with everything
else held (the set-points, the other injections, and the bus types). No extra power flow is
needed. The slack picks up the difference.
"""

from dataclasses import dataclass

import numpy as np
from scipy.sparse.linalg import splu

from solver import jacobian_pattern, jacobian_sparse, power_injections


@dataclass
class Sensitivities:
    """The four blocks of J^-1 in MW, MVAr and degrees. Entry [a, b] is the effect on the bus
    row_names[a] of injecting 1 MW or 1 MVAr more at the bus column_names[b].

    P can change at every bus except the slack, Q only at PQ buses (a PV bus adjusts its own Q).
    The angle can change everywhere except at the slack, and |V| only at PQ buses.
    """
    non_slack_names: list    # rows of dtheta_..., columns of ..._dp
    pq_names: list           # rows of dv_..., columns of ..._dq
    dtheta_dp: np.ndarray    # degrees per MW
    dtheta_dq: np.ndarray    # degrees per MVAr
    dv_dp: np.ndarray        # pu per MW
    dv_dq: np.ndarray        # pu per MVAr


def sensitivities(Ybus, bus_type, bus_names, V_mag, V_ang, base_mva):
    """Invert the Jacobian at the solution and split it into its blocks.

    V_mag, V_ang (rad), bus_type and bus_names are for the buses in Ybus, in the same order.
    """
    non_slack = [k for k, t in enumerate(bus_type) if t != "slack"]
    pq = [k for k, t in enumerate(bus_type) if t == "pq"]
    n = len(non_slack)
    names_non_slack = [bus_names[k] for k in non_slack]
    names_pq = [bus_names[k] for k in pq]
    if n == 0:                                        # every bus is a slack: nothing can change
        empty = np.zeros((0, 0))
        return Sensitivities([], [], empty, empty, empty, empty)

    P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
    J = jacobian_sparse(jacobian_pattern(Ybus, non_slack, pq), V_mag, V_ang, P_calc, Q_calc)

    # One LU factorisation, then one solve per column of the identity matrix.
    J_inv = splu(J).solve(np.eye(J.shape[0]))

    # Rows: the angles of the non-slack buses, then |V| of the PQ buses.
    # Columns: P of the non-slack buses, then Q of the PQ buses. 1 MW = 1/base_mva pu.
    return Sensitivities(
        names_non_slack, names_pq,
        dtheta_dp=np.rad2deg(J_inv[:n, :n]) / base_mva,
        dtheta_dq=np.rad2deg(J_inv[:n, n:]) / base_mva,
        dv_dp=J_inv[n:, :n] / base_mva,
        dv_dq=J_inv[n:, n:] / base_mva)


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from network import bus_data, bus_index, build_ybus
    from solver import newton_raphson

    # Check against real power flows: inject a little more at one bus, solve again, and divide.
    # Buses are compared by name, so a mix-up between bus numbers and positions would show.
    step_mw = 0.01
    for case in ["ieee14", "ieee30", "ieee57", "ieee118"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        names = list(idx)
        base_mva = tables["Network"]["base_mva"][0]
        Ybus, _ = build_ybus(tables, idx)
        bus_type, P_spec, Q_spec, V_start, A_start = bus_data(tables, idx)
        V0, A0, *_ = newton_raphson(Ybus, bus_type, P_spec, Q_spec, V_start, A_start, tol=1e-12)
        s = sensitivities(Ybus, bus_type, names, V0, A0, base_mva)

        def moved(bus, dP, dQ):
            """Change of |V| (pu) and angle (deg) per MW or MVAr, from two full power flows
            (a step up and a step down, so the curvature cancels)."""
            result = []
            for sign in (1, -1):
                P, Q = P_spec.copy(), Q_spec.copy()
                P[idx[bus]] += sign * dP / base_mva
                Q[idx[bus]] += sign * dQ / base_mva
                V, A, *_ = newton_raphson(Ybus, bus_type, P, Q, V0, A0, tol=1e-12)
                result.append((V, np.rad2deg(A)))
            (V_up, A_up), (V_down, A_down) = result
            return (V_up - V_down) / (2 * step_mw), (A_up - A_down) / (2 * step_mw)

        pq_rows = [idx[b] for b in s.pq_names]
        ns_rows = [idx[b] for b in s.non_slack_names]
        worst = 0.0
        for b, bus in enumerate(s.pq_names):
            dV, dA = moved(bus, 0, step_mw)
            worst = max(worst, np.abs(dV[pq_rows] - s.dv_dq[:, b]).max(),
                        np.abs(dA[ns_rows] - s.dtheta_dq[:, b]).max())
        for b, bus in enumerate(s.non_slack_names):
            dV, dA = moved(bus, step_mw, 0)
            worst = max(worst, np.abs(dV[pq_rows] - s.dv_dp[:, b]).max(),
                        np.abs(dA[ns_rows] - s.dtheta_dp[:, b]).max())
        a, b = np.unravel_index(np.argmax(s.dv_dq), s.dv_dq.shape)
        print(f"{case}: largest difference from full power flows {worst:.1e}; largest d|V|/dQ: "
              f"{s.dv_dq[a, b]:.5f} pu/MVAr at {s.pq_names[a]} for Q at {s.pq_names[b]}; smallest {s.dv_dq.min():.1e}")
