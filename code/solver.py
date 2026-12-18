import warnings
from dataclasses import dataclass
from time import perf_counter

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import MatrixRankWarning, spsolve


# Newton-Raphson stops early, as diverged, when the largest mismatch grows past
# this many times its value at the start.
DIVERGENCE_FACTOR = 1e4

# Q limits: a limit or a set-point counts as passed only beyond this margin (pu), so that
# rounding does not switch a bus back and forth.
Q_MARGIN = 1e-5
V_MARGIN = 1e-6
MAX_SOLVES = 30           # stop switching after this many solves
MAX_RETURNS = 3           # a bus may go back to PV this many times; after that it stays PQ

# |V| = 0 satisfies the equations at a bus without load or generation, but no network runs like
# that. A solution with |V| below this (pu) is not accepted.
ZERO_VOLTAGE = 0.01


def power_injections(Ybus, V_mag, V_ang):
    """Calculated P and Q injected at every bus (pu) for the given voltages."""
    V = V_mag * np.exp(1j * V_ang)
    S = V * np.conj(Ybus @ V)
    return S.real, S.imag


def mismatch(P_spec, Q_spec, P_calc, Q_calc, non_slack, pq):
    """Mismatch vector: [dP of non-slack buses, dQ of PQ buses]."""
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


@dataclass
class JacobianPattern:
    """Where every Jacobian entry goes. It depends only on Ybus and the bus types,
    so it is worked out once per solve and used in every iteration."""
    i: np.ndarray            # bus pairs (i[e], k[e]) of the off-diagonal Ybus entries
    k: np.ndarray
    G: np.ndarray            # G_ik and B_ik of each pair
    B: np.ndarray
    Gii: np.ndarray          # G_ii and B_ii of every bus
    Bii: np.ndarray
    keep_off: list           # per block (dP/dtheta, dP/d|V|, dQ/dtheta, dQ/d|V|): which off-diagonal values are in J
    keep_diag: list          # the same for the diagonal values
    rows: np.ndarray         # J row and column of every kept value, in the order they are concatenated
    cols: np.ndarray
    size: int                # J is size x size


def jacobian_pattern(Ybus, non_slack, pq):
    """Work out where each value of the Jacobian goes (see JacobianPattern)."""
    n = Ybus.shape[0]

    # Off-diagonal entries: one for every nonzero Y_ik with i != k (both ends of each branch).
    Y = sp.coo_matrix(Ybus)              # row, col and value of every nonzero entry of Ybus
    off = Y.row != Y.col                 # True for the off-diagonal ones
    i = Y.row[off]                       # arrays: entry number e is the bus pair (i[e], k[e])
    k = Y.col[off]

    # Position of each bus's unknowns in J, -1 if the bus has none.
    # J's rows use the same numbering: P equations of non_slack, then Q equations of pq.
    pos_theta = np.full(n, -1)
    pos_theta[non_slack] = np.arange(len(non_slack))          # row of P_i, column of theta_i
    pos_V = np.full(n, -1)
    pos_V[pq] = len(non_slack) + np.arange(len(pq))           # row of Q_i, column of |V_i|

    # The four blocks, as (row of the equation, column of the unknown):
    # dP/dtheta (J1), dP/d|V| (J2), dQ/dtheta (J3), dQ/d|V| (J4)
    blocks = [(pos_theta, pos_theta), (pos_theta, pos_V), (pos_V, pos_theta), (pos_V, pos_V)]

    keep_off, keep_diag, rows, cols = [], [], [], []
    for row_of, col_of in blocks:            # off-diagonal values: equation of bus i, unknown of bus k
        keep = (row_of[i] >= 0) & (col_of[k] >= 0)
        keep_off.append(keep)
        rows.append(row_of[i][keep])
        cols.append(col_of[k][keep])
    for row_of, col_of in blocks:            # diagonal values: equation and unknown of the same bus
        keep = (row_of >= 0) & (col_of >= 0)
        keep_diag.append(keep)
        rows.append(row_of[keep])
        cols.append(col_of[keep])

    return JacobianPattern(i=i, k=k, G=Y.data[off].real, B=Y.data[off].imag,
                           Gii=Ybus.diagonal().real, Bii=Ybus.diagonal().imag,
                           keep_off=keep_off, keep_diag=keep_diag,
                           rows=np.concatenate(rows), cols=np.concatenate(cols),
                           size=len(non_slack) + len(pq))


def jacobian_sparse(pattern, V_mag, V_ang, P_calc, Q_calc):
    """Polar Jacobian [[J1, J2], [J3, J4]] as a sparse matrix.

    Same formulas as jacobian(), but each one is evaluated once for all the
    nonzero entries of Ybus at the same time, instead of in a double loop.
    The values are put where jacobian_pattern() says.
    """
    V = V_mag
    i, k, G, B = pattern.i, pattern.k, pattern.G, pattern.B
    Gii, Bii = pattern.Gii, pattern.Bii
    theta = V_ang[i] - V_ang[k]          # theta_ik of each pair

    # Four off-diagonal formulas: the "elif Ybus[i, k] != 0" lines of jacobian(),
    # written once with the arrays V[i], V[k], G, B, theta in place of single numbers
    dP_dtheta_off = V[i] * V[k] * (G * np.sin(theta) - B * np.cos(theta))   # dP_i/dtheta_k
    dP_dV_off = V[i] * (G * np.cos(theta) + B * np.sin(theta))              # dP_i/d|V_k|
    dQ_dtheta_off = -V[i] * V[k] * (G * np.cos(theta) + B * np.sin(theta))  # dQ_i/dtheta_k
    dQ_dV_off = V[i] * (G * np.sin(theta) - B * np.cos(theta))              # dQ_i/d|V_k|


    # Four diagonal formulas: the "if i == k" lines of jacobian(),
    # with the arrays V, P_calc, Q_calc, Gii, Bii (all of length n)
    dP_dtheta_diag = -Q_calc - Bii * (V ** 2)                         # dP_i/dtheta_i
    dP_dV_diag = (P_calc / V) + Gii * V                            # dP_i/d|V_i|
    dQ_dtheta_diag = P_calc - Gii * (V ** 2)                          # dQ_i/dtheta_i
    dQ_dV_diag = (Q_calc / V) - Bii * V                            # dQ_i/d|V_i|


    # Keep the values that are in J, in the same order as pattern.rows and pattern.cols
    off_values = [dP_dtheta_off, dP_dV_off, dQ_dtheta_off, dQ_dV_off]
    diag_values = [dP_dtheta_diag, dP_dV_diag, dQ_dtheta_diag, dQ_dV_diag]
    values = np.concatenate(
        [v[keep] for v, keep in zip(off_values, pattern.keep_off)] +
        [v[keep] for v, keep in zip(diag_values, pattern.keep_diag)])
    return sp.csc_matrix((values, (pattern.rows, pattern.cols)),
                         shape=(pattern.size, pattern.size))   # CSC is the format spsolve works in


def largest_mismatch(Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang):
    """The largest power mismatch at the given voltages: (bus number, "P" or "Q", mismatch in pu).

    P is checked at the non-slack buses and Q at the PQ buses, as in mismatch().
    """
    P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
    bus_type = np.array(bus_type)
    dP = np.where(bus_type != "slack", P_spec - P_calc, 0.0)
    dQ = np.where(bus_type == "pq", Q_spec - Q_calc, 0.0)
    kP = int(np.argmax(np.abs(dP)))
    kQ = int(np.argmax(np.abs(dQ)))
    if abs(dP[kP]) >= abs(dQ[kQ]):
        return kP, "P", float(dP[kP])
    return kQ, "Q", float(dQ[kQ])


def newton_raphson(Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang, tol=1e-8, max_iter=20):
    """Polar Newton-Raphson power flow.

    Returns V_mag, V_ang (rad), iterations used, converged flag, mismatch history,
    and the time (s) spent in each part, summed over all iterations.

    It stops before max_iter, not converged, when the solution blows up: the largest
    mismatch grows past DIVERGENCE_FACTOR times its starting value (or to NaN), or J
    becomes singular after the first iteration. A J that is singular from the start
    raises LinAlgError: a bus or a group of buses has no path to the slack.
    If it does not converge, the voltages returned are those of the iteration with
    the smallest mismatch (the closest it got to a solution).
    """
    non_slack = [k for k, t in enumerate(bus_type) if t != "slack"]
    pq = [k for k, t in enumerate(bus_type) if t == "pq"]

    V_mag = V_mag.copy()
    V_ang = V_ang.copy()
    history = []
    timings = {"NR mismatch": 0.0, "NR Jacobian": 0.0, "NR linear solve": 0.0}
    best_mismatch, best_V = np.inf, (V_mag.copy(), V_ang.copy())   # closest to a solution so far

    # Where each Jacobian value goes: the same in every iteration, so worked out once.
    # (It has to be worked out again if the bus types change during the solve.)
    t = perf_counter()
    pattern = jacobian_pattern(Ybus, non_slack, pq)
    timings["NR Jacobian"] += perf_counter() - t

    for it in range(max_iter + 1):
        t = perf_counter()
        P_calc, Q_calc = power_injections(Ybus, V_mag, V_ang)
        mis = mismatch(P_spec, Q_spec, P_calc, Q_calc, non_slack, pq)
        timings["NR mismatch"] += perf_counter() - t
        history.append(np.abs(mis).max(initial=0.0))   # initial: 0 if there are no unknowns at all

        if history[-1] < tol:
            return V_mag, V_ang, it, True, history, timings
        if history[-1] < best_mismatch:
            best_mismatch, best_V = history[-1], (V_mag.copy(), V_ang.copy())
        if it == max_iter:
            break
        if not np.isfinite(history[-1]) or history[-1] > DIVERGENCE_FACTOR * history[0] or np.any(V_mag == 0):
            break                                    # diverging: no point in going on (and J divides by |V|)

        t = perf_counter()
        J = jacobian_sparse(pattern, V_mag, V_ang, P_calc, Q_calc)
        timings["NR Jacobian"] += perf_counter() - t

        t = perf_counter()
        with warnings.catch_warnings():              # a singular J is handled just below
            warnings.simplefilter("ignore", MatrixRankWarning)
            dx = spsolve(J, mis)
        timings["NR linear solve"] += perf_counter() - t
        # spsolve does not stop on a singular J: it returns NaN.
        if not np.all(np.isfinite(dx)):
            if it == 0:
                # Singular from the start: the structure is the problem (a bus cut off from
                # the slack). Raise the same error np.linalg.solve did.
                raise np.linalg.LinAlgError("Singular matrix")
            break                                    # singular later on: the solution is falling apart
        # The first len(non_slack) entries of dx are added to the angles of
        # the non_slack buses, and the rest to the magnitudes of the pq buses
        V_ang[non_slack] += dx[:len(non_slack)]
        V_mag[pq] += dx[len(non_slack):]

    return best_V[0], best_V[1], it, False, history, timings      # not converged


@dataclass
class QLimitResult:
    """What newton_raphson_q_limits did besides solving."""
    bus_type: list           # types at the end: a PV bus at a limit is "pq"
    at_limit: list           # per bus: "max", "min" or ""
    switches: list           # (number of the solve, bus number, "max", "min" or "pv"), in order
    solve_of: list           # for every entry of the mismatch history: which solve it belongs to
    settled: bool            # False if it stopped at MAX_SOLVES with buses still switching


def newton_raphson_q_limits(Ybus, bus_type, P_spec, Q_spec, Q_min, Q_max, V_mag, V_ang,
                            tol=1e-8, max_iter=20, V_set=None, at_limit=None):
    """Newton-Raphson power flow in which the generators keep to their Q limits.

    Q_min, Q_max: the lowest and highest Q that can be injected at each bus (pu), with the
    loads of the bus already subtracted, so they compare directly with Q_calc.
    V_set, at_limit: only for starting from an earlier solution (the load sweep does). V_set has
    the voltage set-points, because V_mag then holds the earlier voltages. at_limit says which
    buses were at a limit there ("max", "min" or ""), so that those start as PQ straight away.

    1. Solve with newton_raphson.
    2. Compare every bus that started as PV with its limits:
       - PV and Q above Q_max or below Q_min: it becomes PQ, with Q fixed at that limit.
       - PQ at Q_max and |V| above its set-point: it needs less Q than Q_max, so back to PV.
       - PQ at Q_min and |V| below its set-point: it needs more Q than Q_min, so back to PV.
    3. If any bus was switched, solve again from the voltages just found. Otherwise done.

    Returns the same six values as newton_raphson (iterations, history and timings cover all
    the solves), and a QLimitResult.
    """
    bus_type = list(bus_type)
    Q_spec = Q_spec.copy()
    V_set = V_mag.copy() if V_set is None else V_set  # voltage set-points of the PV buses
    pv_buses = [k for k, t in enumerate(bus_type) if t == "pv"]
    at_limit = list(at_limit) if at_limit is not None else [""] * len(bus_type)
    for k in pv_buses:                                # buses that start at a limit
        if at_limit[k]:
            limit = Q_max[k] if at_limit[k] == "max" else Q_min[k]
            if np.isfinite(limit):
                bus_type[k], Q_spec[k] = "pq", limit
            else:                                     # its generator is gone, and the limit with it
                at_limit[k], V_mag = "", np.where(np.arange(len(V_mag)) == k, V_set, V_mag)
    returns = [0] * len(bus_type)                     # how often each bus went back to PV
    switches, solve_of, history, timings = [], [], [], {}
    total_iterations = 0

    for solve in range(1, MAX_SOLVES + 1):
        try:
            V_mag, V_ang, iters, converged, new_history, new_timings = newton_raphson(
                Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang, tol, max_iter)
        except np.linalg.LinAlgError:
            if solve == 1:
                raise                                 # wrong data, as in newton_raphson
            converged, settled = False, True          # J became singular after the last switch
            history.append(np.inf)
            solve_of.append(solve)
            break
        total_iterations += iters
        history += new_history
        solve_of += [solve] * len(new_history)
        for part, seconds in new_timings.items():
            timings[part] = timings.get(part, 0.0) + seconds
        settled = True
        if not converged or V_mag.min() < ZERO_VOLTAGE:
            break

        # Work out all the changes first. They are applied only if another solve follows, so
        # that the voltages returned always belong to the bus types returned.
        changes = []                                  # (bus, "max", "min" or "pv")
        stuck = False                                 # a bus should go back to PV, but did so too often
        _, Q_calc = power_injections(Ybus, V_mag, V_ang)
        for k in pv_buses:
            if bus_type[k] == "pv":
                if Q_calc[k] > Q_max[k] + Q_MARGIN:
                    changes.append((k, "max"))
                elif Q_calc[k] < Q_min[k] - Q_MARGIN:
                    changes.append((k, "min"))
            else:
                above = V_mag[k] > V_set[k] + V_MARGIN
                below = V_mag[k] < V_set[k] - V_MARGIN
                if (at_limit[k] == "max" and above) or (at_limit[k] == "min" and below):
                    if returns[k] < MAX_RETURNS:
                        changes.append((k, "pv"))
                    else:
                        stuck = True
        settled = not changes and not stuck
        if not changes or solve == MAX_SOLVES:
            break

        for k, what in changes:
            if what == "pv":
                bus_type[k], at_limit[k] = "pv", ""
                V_mag[k] = V_set[k]
                returns[k] += 1
            else:
                bus_type[k], at_limit[k] = "pq", what
                Q_spec[k] = Q_max[k] if what == "max" else Q_min[k]
            switches.append((solve, k, what))

    return (V_mag, V_ang, total_iterations, converged, history, timings,
            QLimitResult(bus_type, at_limit, switches, solve_of, settled))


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
        J_sparse = jacobian_sparse(jacobian_pattern(Ybus, non_slack, pq), V_mag, V_ang, P_calc, Q_calc)
        Y_dense = Ybus.toarray() if sp.issparse(Ybus) else Ybus     # the loops need a dense Ybus
        J_loops = jacobian(Y_dense, V_mag, V_ang, P_calc, Q_calc, non_slack, pq)
        print(f"  Jacobian {J_sparse.shape}: {J_sparse.nnz} stored entries of {J_loops.size}, "
              f"max difference from the loops {abs(J_sparse.toarray() - J_loops).max():.1e}")