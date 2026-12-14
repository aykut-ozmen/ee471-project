from time import perf_counter
import numpy as np


def power_injections(Ybus, V_mag, V_ang):
    """Calculated P and Q injected at every bus (pu) for the given voltages."""
    V = V_mag * np.exp(1j * V_ang)
    S = V * np.conj(Ybus @ V)
    return S.real, S.imag


def mismatch(P_spec, Q_spec, P_calc, Q_calc, non_slack, pq):
    """Mismatch vector: [dP of non-slack buses, dQ of PQ buses]."""
    # TODO 14: dP = ... (only non_slack buses), dQ = ... (only pq buses)
    dP = P_spec[non_slack] - P_calc[non_slack]
    dQ = Q_spec[pq] - Q_calc[pq]
    return np.concatenate([dP, dQ])


def jacobian(Ybus, V_mag, V_ang, P_calc, Q_calc, non_slack, pq):
    """Polar Jacobian [[J1, J2], [J3, J4]]."""
    G = Ybus.real
    B = Ybus.imag
    V = V_mag

    J1 = np.zeros((len(non_slack), len(non_slack)))   # dP/dtheta
    J2 = np.zeros((len(non_slack), len(pq)))          # dP/d|V|
    J3 = np.zeros((len(pq), len(non_slack)))          # dQ/dtheta
    J4 = np.zeros((len(pq), len(pq)))                 # dQ/d|V|

    for a, i in enumerate(non_slack):          # P equations (rows of J1, J2)

        for b, k in enumerate(non_slack):      # angle unknowns (columns of J1)
            if i == k:
                J1[a, b] = -Q_calc[i] - B[i, i] * (V[i] ** 2)           # dP_i/dtheta_i
            elif Ybus[i, k] != 0:
                theta = V_ang[i] - V_ang[k]
                J1[a, b] = V[i] * V[k] * (
                    G[i, k] * np.sin(theta) - B[i, k] * np.cos(theta)) # dP_i/dtheta_k
                
        for b, k in enumerate(pq):             # magnitude unknowns (columns of J2)
            if i == k:
                J2[a, b] = (P_calc[i] / V[i]) + G[i, i] * V[i]         # dP_i/d|V_i|
            elif Ybus[i, k] != 0:
                theta = V_ang[i] - V_ang[k]
                J2[a, b] = V[i] * (
                    G[i, k] * np.cos(theta) + B[i, k] * np.sin(theta)) # dP_i/d|V_k|

    for a, i in enumerate(pq):                 # Q equations (rows of J3, J4)

        for b, k in enumerate(non_slack):
            if i == k:
                J3[a, b] = P_calc[i] - G[i, i] * (V[i] ** 2)                 # dQ_i/dtheta_i
            elif Ybus[i, k] != 0:
                theta = V_ang[i] - V_ang[k]
                J3[a, b] = -V[i] * V[k] * (
                    G[i, k] * np.cos(theta) + B[i, k] * np.sin(theta)) # dQ_i/dtheta_k
                
        for b, k in enumerate(pq):
            if i == k:
                J4[a, b] = (Q_calc[i] / V[i]) - B[i, i] * V[i]         # dQ_i/d|V_i|
            elif Ybus[i, k] != 0:
                theta = V_ang[i] - V_ang[k]
                J4[a, b] = V[i] * (
                    G[i, k] * np.sin(theta) - B[i, k] * np.cos(theta)) # dQ_i/d|V_k|

    return np.block([[J1, J2], [J3, J4]])


def newton_raphson(Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang, tol=1e-8, max_iter=20):
    """Polar Newton-Raphson load flow.

    Returns V_mag, V_ang (rad), iterations used, converged flag, mismatch history,
    and the time (s) spent in each part, summed over all iterations.
    """
    non_slack = [k for k, t in enumerate(bus_type) if t != "slack"]
    pq = [k for k, t in enumerate(bus_type) if t == "pq"]

    V_mag = V_mag.copy()
    V_ang = V_ang.copy()
    history = []
    timings = {"NR mismatch": 0.0, "NR Jacobian": 0.0, "NR linear solve": 0.0}

    for it in range(max_iter + 1):
        t = perf_counter()
        P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
        mis = mismatch(P_spec, Q_spec, P_calc, Q_calc, non_slack, pq)
        timings["NR mismatch"] += perf_counter() - t
        history.append(np.abs(mis).max())

        if history[-1] < tol:
            return V_mag, V_ang, it, True, history, timings
        if it == max_iter:
            break

        t = perf_counter()
        J = jacobian(Ybus, V_mag, V_ang, P_calc, Q_calc, non_slack, pq)
        timings["NR Jacobian"] += perf_counter() - t

        t = perf_counter()
        dx = np.linalg.solve(J, mis)
        timings["NR linear solve"] += perf_counter() - t
        # The first len(non_slack) entries of dx are added to the angles of
        # the non_slack buses, and the rest to the magnitudes of the pq buses
        V_ang[non_slack] += dx[:len(non_slack)]
        V_mag[pq] += dx[len(non_slack):]

    return V_mag, V_ang, max_iter, False, history, timings


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from network import bus_index, build_ybus, bus_data

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        Ybus, Y_branch = build_ybus(tables, idx)
        bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)

        V_mag, V_ang, iters, converged, history, timings = newton_raphson(
            Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang)

        err_vm = 0.0
        err_va = 0.0
        for r in tables["Result_Node"].itertuples():
            k = idx[r.node]
            err_vm = max(err_vm, abs(V_mag[k] - r.vm_pu))
            err_va = max(err_va, abs(np.rad2deg(V_ang[k]) - r.va_degree))

        print(f"{case}: converged={converged} in {iters} iterations, "
              f"max |V| error {err_vm:.1e} pu, max angle error {err_va:.1e} deg")
        print("  " + ", ".join(f"{part} {sec * 1000:.1f} ms" for part, sec in timings.items()))
        if case == "ieee14":
            print("  mismatch per iteration:", [f"{m:.1e}" for m in history])