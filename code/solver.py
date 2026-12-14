from time import perf_counter

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import spsolve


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
                J1[a, b] = -Q_calc[i] - B[i, i] * (V[i] ** 2)          # dP_i/dtheta_i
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
                J3[a, b] = P_calc[i] - G[i, i] * (V[i] ** 2)           # dQ_i/dtheta_i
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


def jacobian_sparse(Ybus, V_mag, V_ang, P_calc, Q_calc, non_slack, pq):
    """Polar Jacobian [[J1, J2], [J3, J4]] as a sparse matrix.

    Same formulas as jacobian(), but each one is evaluated once for all the
    nonzero entries of Ybus at the same time, instead of in a double loop.
    Works with Ybus as a dense numpy array or as a scipy sparse matrix.
    """
    V = V_mag
    n = len(V)

    # Off-diagonal entries: one for every nonzero Y_ik with i != k (both ends of each branch).
    Y = sp.coo_matrix(Ybus)              # row, col and value of every nonzero entry of Ybus
    off = Y.row != Y.col                 # True for the off-diagonal ones
    i = Y.row[off]                       # arrays: entry number e is the bus pair (i[e], k[e])
    k = Y.col[off]
    G = Y.data[off].real                 # G_ik and B_ik of each pair
    B = Y.data[off].imag
    theta = V_ang[i] - V_ang[k]          # theta_ik of each pair

    # Four off-diagonal formulas: the "elif Ybus[i, k] != 0" lines of jacobian(),
    # written once with the arrays V[i], V[k], G, B, theta in place of single numbers
    dP_dtheta_off = V[i] * V[k] * (G * np.sin(theta) - B * np.cos(theta))   # dP_i/dtheta_k
    dP_dV_off = V[i] * (G * np.cos(theta) + B * np.sin(theta))              # dP_i/d|V_k|
    dQ_dtheta_off = -V[i] * V[k] * (G * np.cos(theta) + B * np.sin(theta))  # dQ_i/dtheta_k
    dQ_dV_off = V[i] * (G * np.sin(theta) - B * np.cos(theta))              # dQ_i/d|V_k|

    # Diagonal entries: one for every bus.
    Gii = Ybus.diagonal().real           # G_ii and B_ii of every bus (arrays of length n)
    Bii = Ybus.diagonal().imag

    # Four diagonal formulas: the "if i == k" lines of jacobian(),
    # with the arrays V, P_calc, Q_calc, Gii, Bii (all of length n)
    dP_dtheta_diag = -Q_calc - Bii * (V ** 2)                         # dP_i/dtheta_i
    dP_dV_diag = (P_calc / V) + Gii * V                            # dP_i/d|V_i|
    dQ_dtheta_diag = P_calc - Gii * (V ** 2)                          # dQ_i/dtheta_i
    dQ_dV_diag = (Q_calc / V) - Bii * V                            # dQ_i/d|V_i|

    def n_by_n(off_values, diag_values):
        """Sparse n x n matrix: off_values at the pairs (i, k), diag_values on the diagonal."""
        return (sp.coo_matrix((off_values, (i, k)), shape=(n, n)) + sp.diags(diag_values)).tocsr()

    dP_dtheta = n_by_n(dP_dtheta_off, dP_dtheta_diag)    # all buses x all buses
    dP_dV = n_by_n(dP_dV_off, dP_dV_diag)
    dQ_dtheta = n_by_n(dQ_dtheta_off, dQ_dtheta_diag)
    dQ_dV = n_by_n(dQ_dV_off, dQ_dV_diag)

    # Keep only the rows of the equations and the columns of the unknowns.
    # M[rows][:, columns] picks those rows of M, then those columns.
    J1 = dP_dtheta[non_slack][:, non_slack]  # P equations of non-slack buses, angles of non-slack buses
    J2 = dP_dV[non_slack][:, pq]             # P equations of non-slack buses, magnitudes of PQ buses
    J3 = dQ_dtheta[pq][:, non_slack]         # Q equations of PQ buses, angles of non-slack buses
    J4 = dQ_dV[pq][:, pq]                    # Q equations of PQ buses, magnitudes of PQ buses
    return sp.bmat([[J1, J2], [J3, J4]], format="csc")   # CSC is the format spsolve works in


def newton_raphson(Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang, tol=1e-8, max_iter=20):
    """Polar Newton-Raphson power flow.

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
        J = jacobian_sparse(Ybus, V_mag, V_ang, P_calc, Q_calc, non_slack, pq)
        timings["NR Jacobian"] += perf_counter() - t

        t = perf_counter()
        dx = spsolve(J, mis)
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

        # jacobian_sparse must give exactly the same matrix as the loops (checked at the flat start)
        bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
        non_slack = [k for k, t in enumerate(bus_type) if t != "slack"]
        pq = [k for k, t in enumerate(bus_type) if t == "pq"]
        P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
        J_sparse = jacobian_sparse(Ybus, V_mag, V_ang, P_calc, Q_calc, non_slack, pq)
        Y_dense = Ybus.toarray() if sp.issparse(Ybus) else Ybus     # the loops need a dense Ybus
        J_loops = jacobian(Y_dense, V_mag, V_ang, P_calc, Q_calc, non_slack, pq)
        print(f"  Jacobian {J_sparse.shape}: {J_sparse.nnz} nonzeros of {J_loops.size}, "
              f"max difference from the loops {abs(J_sparse.toarray() - J_loops).max():.1e}")