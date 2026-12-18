"""How much the voltages change when a bus injects a little more P or Q.

At a solution, Newton-Raphson's own equation

    J * [d_theta; d_|V|] = [dP; dQ]

holds for any small change, so

    [d_theta; d_|V|] = J^-1 * [dP; dQ].

Each column of J^-1 is the effect of 1 pu more P or Q injected at one bus, with everything
else held (the set-points, the other injections, and the bus types). No extra power flow is
needed. The slack picks up the difference.

    sensitivities_of(result)   the whole matrices, for the maps
    effect_on_voltage(...)     what 1 MW or 1 MVAr more at every bus does to one number:
    effect_on_losses(...)      a voltage, the total losses, or the loading of a branch
    effect_on_loading(...)
    closeness_order(...)       puts buses that influence each other next to each other
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.sparse.linalg import splu
from scipy.spatial.distance import squareform

from solver import jacobian_pattern, jacobian_sparse, power_injections
from stability import solution_jacobian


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


def sensitivities_of(result):
    """The sensitivities for a converged engine.PowerFlowResult."""
    net = result.network
    return sensitivities(net.Ybus, net.bus_type, [result.bus_names[k] for k in net.on],
                         net.V_mag, net.V_ang, result.base_mva)


@dataclass
class Effect:
    """What injecting 1 MW or 1 MVAr more at a bus does to one number (a voltage, a loading, ...)."""
    p_buses: list            # every bus but the slack
    per_mw: np.ndarray
    q_buses: list            # PQ buses: at the others Q is not free
    per_mvar: np.ndarray


def _effect(result, by_angle, by_voltage):
    """The effect on a number y, given dy/dtheta (rad) and dy/d|V| (pu) for every solved bus.

    A change of the injections moves the voltages by dx = J^-1 * dS, and y by g^T * dx, where g has
    the derivatives of y. So the effects of all the injections are g^T * J^-1, the solution e of
    J^T * e = g: one solve gives them for every bus at once.
    """
    net = result.network
    J, non_slack, pq = solution_jacobian(net)
    g = np.concatenate([by_angle[non_slack], by_voltage[pq]])
    e = splu(J).solve(g, trans="T") / result.base_mva if len(g) else g
    names = [result.bus_names[k] for k in net.on]
    return Effect([names[k] for k in non_slack], e[:len(non_slack)], [names[k] for k in pq], e[len(non_slack):])


def effect_on_voltage(result, buses):
    """Effect on |V| (pu) at a bus, or on the average |V| of several buses. Only PQ buses can change."""
    net = result.network
    by_voltage = np.zeros(len(net.on))
    for k, bus_number in enumerate(net.on):
        if result.bus_names[bus_number] in buses:
            by_voltage[k] = 1 / len(buses)
    return _effect(result, np.zeros(len(net.on)), by_voltage)


def effect_on_losses(result):
    """Effect on the total P losses (MW).

    P_loss = Re(sum of V_i * conj(I_i)) with I = Y_branch * V, so
    dP_loss = Re(sum of g_k * dV_k) with g = conj(I) + Y_branch^T * conj(V).
    """
    net = result.network
    unit = np.exp(1j * net.V_ang)
    V = net.V_mag * unit
    g = np.conj(net.Y_branch @ V) + net.Y_branch.T @ np.conj(V)
    # V_k = |V_k| * e^(j*theta_k), so dV_k = e^(j*theta_k) * d|V_k| + j * V_k * dtheta_k
    return _effect(result, (g * 1j * V).real * result.base_mva, (g * unit).real * result.base_mva)


def effect_on_loading(result, row):
    """Effect on the loading (%) of one branch. row: its row in result.branch_flows."""
    net = result.network
    flows = result.branch_flows.iloc[row]
    n_lines = len(net.tables["Line"])
    table, table_row = ("Line", row) if row < n_lines else ("Transformer", row - n_lines)
    branch = next(br for br in net.branches if br.table == table and br.row == table_row)
    position = {k: a for a, k in enumerate(net.on)}
    i, j = position[branch.i], position[branch.j]
    unit = np.exp(1j * net.V_ang)
    V = net.V_mag * unit

    # The loading follows from the larger end current (the larger winding current, relative to its
    # rating). Find that end: I = Y_a * V_i + Y_b * V_j.
    ends = [(branch.Yii, branch.Yij), (branch.Yji, branch.Yjj)]
    if table == "Line":
        relative = [flows["i_from_ka"], flows["i_to_ka"]]
    else:
        tr = net.tables["Transformer"].iloc[table_row]
        relative = [flows["i_from_ka"] * tr["vn_hv_kv"], flows["i_to_ka"] * tr["vn_lv_kv"]]
    Ya, Yb = ends[int(np.argmax(relative))]
    I = Ya * V[i] + Yb * V[j]
    by_angle, by_voltage = np.zeros(len(net.on)), np.zeros(len(net.on))
    if abs(I) > 0:
        # d|I| = Re(conj(I) * dI) / |I|, and the loading is proportional to |I|
        factor = np.conj(I) / abs(I) * flows["loading_percent"] / abs(I)
        for k, Y in [(i, Ya), (j, Yb)]:
            by_angle[k] += (factor * Y * 1j * V[k]).real
            by_voltage[k] += (factor * Y * unit[k]).real
    return _effect(result, by_angle, by_voltage)


def closeness_order(matrix):
    """An order of the buses that puts those that influence each other strongly next to each other.

    matrix: a square sensitivity matrix, with the same buses as rows and columns. The influence of
    bus j on bus i, relative to its influence on itself, is a_ij = S_ij / S_jj. The electrical
    distance is -log(a_ij * a_ji): 0 for buses that move together, large for buses that don't.
    The buses are then grouped step by step, the closest ones first (hierarchical clustering).
    """
    n = len(matrix)
    if n < 3:
        return np.arange(n)
    own = np.abs(np.diag(matrix))
    influence = np.abs(matrix) / np.where(own > 0, own, 1.0)
    distance = -np.log(np.clip(influence * influence.T, 1e-12, 1.0))
    np.fill_diagonal(distance, 0.0)
    return leaves_list(linkage(squareform((distance + distance.T) / 2, checks=False), "average", optimal_ordering=n <= 400))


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

    # The effects on one number, against power flows with a little more load in the tables.
    from engine import Settings, run_power_flow
    for case in ["ieee14", "ieee30", "ieee57", "ieee118"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        settings = Settings(tol_pu=1e-12)
        r = run_power_flow(tables, settings)
        bus = r.bus_names[int(np.nanargmin(np.where([t == "pq" for t in r.bus_types], r.vm_pu, 9)))]
        row = int(r.branch_flows["loading_percent"].idxmax())
        effects = {"voltage": effect_on_voltage(r, [bus]), "losses": effect_on_losses(r),
                   "loading": effect_on_loading(r, row)}

        def numbers(column, at, amount):
            new = tables["Load"].iloc[[0]].assign(node=at, p_mw=0.0, q_mvar=0.0)
            new[column] = -amount                             # a negative load injects power
            changed = {**tables, "Load": pd.concat([tables["Load"], new], ignore_index=True)}
            x = run_power_flow(changed, settings, start=r)
            return {"voltage": x.vm_pu[x.bus_names.index(bus)], "losses": x.p_loss_mw,
                    "loading": x.branch_flows["loading_percent"].iat[row]}
        worst = {name: 0.0 for name in effects}
        some = r.bus_names[1::max(1, len(r.bus_names) // 12)]
        for at in some:
            for column, buses, values in [("p_mw", "p_buses", "per_mw"), ("q_mvar", "q_buses", "per_mvar")]:
                up, down = numbers(column, at, step_mw), numbers(column, at, -step_mw)
                for name, e in effects.items():
                    if at in getattr(e, buses):
                        mine = getattr(e, values)[getattr(e, buses).index(at)]
                        worst[name] = max(worst[name], abs(mine - (up[name] - down[name]) / (2 * step_mw)))
        print(f"{case}: effects on |V| at {bus}, the losses and the loading of {r.branch_flows['branch'][row]}, "
              f"largest difference from power flows: " + ", ".join(f"{k} {v:.0e}" for k, v in worst.items()))
