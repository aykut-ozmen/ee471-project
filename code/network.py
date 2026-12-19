from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

from topology import buses_in_service, is_on


def bus_index(tables):
    """Bus name -> row/column number in Ybus (0 .. n-1)."""
    return {name: k for k, name in enumerate(tables["Node"]["name"])}


@dataclass
class Branch:
    """A line or transformer in service, as a two-port between buses i and j (all in pu):

        I_i = Yii * V_i + Yij * V_j        current flowing into the branch from bus i
        I_j = Yji * V_i + Yjj * V_j        current flowing into the branch from bus j

    The same four numbers are stamped into Ybus and used for the branch flows.

    A line whose one end is at a bus out of service is open at that end (open_end = "from" or
    "to"). It is kept as seen from its live end: i = j = the live bus, and only the live end's
    admittance is non-zero (see open_ended).
    """
    table: str               # "Line" or "Transformer"
    row: int                 # row in that table
    i: int                   # bus number of from_node / hv_node
    j: int                   # bus number of to_node / lv_node
    Yii: complex
    Yij: complex
    Yji: complex
    Yjj: complex
    shift: float = 0.0       # phase shift in rad: without load, bus j lags bus i by this angle
    open_end: str = ""       # "from" or "to": that end is at a bus out of service


def branch_ends(table, element):
    """(from bus, to bus) of a line or (HV bus, LV bus) of a transformer, from its row in the case."""
    return (element["from_node"], element["to_node"]) if table == "Line" else (element["hv_node"], element["lv_node"])


def open_ended(table, row, i, j, Yii, Yij, Yji, Yjj, i_on, j_on, shift=0.0):
    """A line with one end at a bus out of service, as seen from its live end.

    No current flows into the dead end, so with the from-end i live:
        I_j = Yji V_i + Yjj V_j = 0   ->   V_j = -Yji V_i / Yjj
        I_i = (Yii - Yij Yji / Yjj) V_i
    The line then acts as a shunt at the live bus (its charging). It is stored with both ends
    at the live bus.
    """
    if i_on:
        return Branch(table, row, i, i, Yii=Yii - Yij * Yji / Yjj, Yij=0, Yji=0, Yjj=0, shift=0.0, open_end="to")
    return Branch(table, row, j, j, Yii=0, Yij=0, Yji=0, Yjj=Yjj - Yji * Yij / Yii, shift=0.0, open_end="from")


def branch_admittances(tables, idx, open_ends=True):
    """The four admittances of every line and transformer that conducts, as a list of Branch.

    Left out: branches out of service, transformers with a bus out of service at either end, and
    lines with both ends at buses out of service. A line with one end at a bus out of service is
    kept, open at that end, when open_ends is True (Settings → Network model); otherwise it is
    left out too.
    """
    base_mva = tables["Network"]["base_mva"][0]
    f_hz = tables["Network"]["f_hz"][0]
    base_kv = dict(zip(tables["Node"]["name"], tables["Node"]["base_kv"]))
    bus_on = buses_in_service(tables, idx)
    branches = []

    for row, line in enumerate(tables["Line"].itertuples()):
        if not is_on(line):
            continue
        i = idx[line.from_node]
        j = idx[line.to_node]
        if not (bus_on[i] or bus_on[j]) or (not open_ends and not (bus_on[i] and bus_on[j])):
            continue

        z_base = (base_kv[line.from_node] ** 2) / base_mva  # z_base of the from-bus in ohms
        z_pu = (line.r_ohm_per_km + 1j * line.x_ohm_per_km) * line.length_km / z_base
        y_series = 1 / z_pu # series impedance and admittance in pu

        y_charge =(line.g_us_per_km * 1e-6 +
                   1j * 2 * np.pi * f_hz * line.c_nf_per_km * 1e-9
        ) * line.length_km * z_base # total charging admittance in pu

        Yii, Yij, Yji, Yjj = y_series + y_charge / 2, -y_series, -y_series, y_series + y_charge / 2
        if bus_on[i] and bus_on[j]:
            branches.append(Branch("Line", row, i, j, Yii=Yii, Yij=Yij, Yji=Yji, Yjj=Yjj))
        else:
            branches.append(open_ended("Line", row, i, j, Yii, Yij, Yji, Yjj, bus_on[i], bus_on[j]))

    for row, tr in enumerate(tables["Transformer"].itertuples()):
        if not is_on(tr):
            continue
        h = idx[tr.hv_node]
        l = idx[tr.lv_node]
        if not (bus_on[h] and bus_on[l]):
            continue
        vb_hv = base_kv[tr.hv_node]
        vb_lv = base_kv[tr.lv_node]

        # series impedance z_k (complex, pu)
        zk_mag = tr.vk_percent / 100 * (base_mva / tr.sn_mva) * (tr.vn_lv_kv / vb_lv) ** 2
        rk = tr.vkr_percent / 100 * (base_mva / tr.sn_mva) * (tr.vn_lv_kv / vb_lv) ** 2
        xk = np.sqrt(max((zk_mag ** 2) - (rk ** 2), 0.0))     # max: rounding can give -1e-20 when they are equal
        z_k = rk + 1j * xk

        # magnetizing admittance Y_m (complex, pu)
        Ym_mag = abs(tr.i0_percent) / 100 * (tr.sn_mva / base_mva) * (vb_lv / tr.vn_lv_kv) ** 2
        gm = tr.pfe_kw / (1000 * base_mva) * (vb_lv / tr.vn_lv_kv) ** 2
        bm = np.sqrt(max((Ym_mag ** 2) - (gm ** 2), 0.0))
        Y_m = gm - 1j * bm

        # off-nominal ratio t and the phase shift, by the course's formula. Its n_tap has no
        # tap_step_degree. The format follows pandapower's data model, which reads tap_step_degree
        # of a "ratio" tap changer as the angle of each step's voltage: n_tap = 1 + n·du·e^(jθ),
        # complex, so a step changes the magnitude and the angle a little. With
        # tap_step_degree = 0, as in all the provided cases, this is exactly the course's formula.
        step = tr.tap_step_percent / 100 * np.exp(1j * np.deg2rad(tr.tap_step_degree))
        n_tap = 1 + (tr.tap_pos - tr.tap_neutral) * step
        vr_hv = tr.vn_hv_kv * n_tap  if tr.tap_side == "hv"  else tr.vn_hv_kv
        vr_lv = tr.vn_lv_kv * n_tap  if tr.tap_side == "lv"  else tr.vn_lv_kv
        t = (vr_hv / vb_hv) / (vr_lv / vb_lv) * np.exp(1j * np.deg2rad(tr.shift_degree))
        tap_angle = np.angle(n_tap) if tr.tap_side == "hv" else -np.angle(n_tap)   # 0 if tap_step_degree is 0
        angle = tr.shift_degree + np.rad2deg(tap_angle)

        if Y_m == 0:
            z_series = z_k
            y_shunt = 0
        else:
            z_a = z_k / 2
            z_m = 1 / Y_m
            z_series = ((z_a ** 2) + 2 * z_a * z_m) / z_m
            y_shunt = 1 / (z_a + 2 * z_m)

        y_series = 1 / z_series
        branches.append(Branch("Transformer", row, h, l,
                               Yii=(y_series + y_shunt) / (abs(t) ** 2), Yij=-y_series / np.conj(t),
                               Yji=-y_series / t, Yjj=y_series + y_shunt,
                               shift=np.deg2rad(angle)))

    return branches


def build_branch_ybus(branches, n):
    """Ybus with lines and transformers only, as a sparse matrix. Shunts are added separately."""
    # Ybus is collected as a list of stamps (row, column, value) instead of a full n x n array.
    rows, cols, vals = [], [], []

    def stamp(r, c, value):
        """Add value to Y[r, c]. Stamps on the same (r, c) are added up when the matrix is built."""
        rows.append(r)
        cols.append(c)
        vals.append(value)

    for br in branches:
        # the four stamps
        stamp(br.i, br.i, br.Yii)
        stamp(br.i, br.j, br.Yij)
        stamp(br.j, br.i, br.Yji)
        stamp(br.j, br.j, br.Yjj)

    # Build the sparse matrix from the stamps. Converting to CSR adds up the stamps that
    # land on the same (r, c), exactly like += did. CSR is fast for Ybus @ V.
    return sp.coo_matrix((vals, (rows, cols)), shape=(n, n), dtype=complex).tocsr()


def shunt_admittances(tables, idx):
    """Shunt admittance at each bus (pu), as a vector of length n."""
    base_mva = tables["Network"]["base_mva"][0]
    base_kv = dict(zip(tables["Node"]["name"], tables["Node"]["base_kv"]))

    y_sh = np.zeros(len(idx), dtype=complex)
    for sh in tables["Shunt"].itertuples():
        if not is_on(sh):
            continue
        k = idx[sh.node]

        # (S1 shunt formula, with sections and nom_u_kv)
        y_sh[k] += sh.sections * (sh.p_mw - 1j * sh.q_mvar) / base_mva * (
            base_kv[sh.node] / sh.nom_u_kv) ** 2

    return y_sh


def build_ybus(tables, idx, branches=None, open_ends=True):
    """Full Ybus = branches + shunts on the diagonal. Returns both, as sparse matrices.

    branches: the list from branch_admittances, if it was already worked out.
    """
    if branches is None:
        branches = branch_admittances(tables, idx, open_ends)
    Y_branch = build_branch_ybus(branches, len(idx))
    Ybus = (Y_branch + sp.diags(shunt_admittances(tables, idx))).tocsr()
    return Ybus, Y_branch


def element_bus_types(tables, idx):
    """Bus types from the elements alone: external grid = slack, generator = PV, the rest PQ.
    The engine uses topology.assign_bus_types, which also handles islands and overrides."""
    bus_type = ["pq"] * len(idx)
    for g in tables["Generator"].itertuples():
        bus_type[idx[g.node]] = "pv"
    for eg in tables["ExternalGrid"].itertuples():
        bus_type[idx[eg.node]] = "slack"
    return bus_type


def bus_loads(tables, idx):
    """P and Q consumed by the loads of each bus (pu)."""
    base_mva = tables["Network"]["base_mva"][0]
    P_load = np.zeros(len(idx))
    Q_load = np.zeros(len(idx))
    for ld in tables["Load"].itertuples():
        if is_on(ld):
            P_load[idx[ld.node]] += ld.p_mw / base_mva
            Q_load[idx[ld.node]] += ld.q_mvar / base_mva
    return P_load, Q_load


def bus_data(tables, idx, bus_type=None, loads=None):
    """Bus types, scheduled injections (pu, generation positive) and start voltages.

    bus_type: the types from topology.assign_bus_types. Without it, they come from the
    elements alone.
    loads: (P_load, Q_load) from bus_loads, if it was already worked out.
    """
    if bus_type is None:
        bus_type = element_bus_types(tables, idx)
    base_mva = tables["Network"]["base_mva"][0]
    n = len(idx)

    # a load consumes, so its p and q (in pu) are subtracted from P_spec and Q_spec
    P_load, Q_load = loads if loads is not None else bus_loads(tables, idx)
    P_spec = -P_load
    Q_spec = -Q_load
    V_mag = np.ones(n)    # flat start: 1 pu ...
    V_ang = np.zeros(n)   # ... and 0 rad (start_angles then follows the slack angle)

    for g in tables["Generator"].itertuples():
        if not is_on(g):
            continue
        k = idx[g.node]
        # add the generator's p (pu) to P_spec[k]
        P_spec[k] += g.p_mw / base_mva
        # q_mvar (an optional column) is used only if bus k is "pq"; at a "pv" bus Q is a result
        Q_spec[k] += getattr(g, "q_mvar", 0.0) / base_mva
        # its vm_pu becomes the voltage magnitude of bus k, if the bus holds its voltage
        if bus_type[k] in ("pv", "slack"):
            V_mag[k] = g.vm_pu

    for eg in tables["ExternalGrid"].itertuples():
        if not is_on(eg):
            continue
        k = idx[eg.node]
        # p_mw and q_mvar (optional columns) are used only if the grid is not the slack
        P_spec[k] += getattr(eg, "p_mw", 0.0) / base_mva
        Q_spec[k] += getattr(eg, "q_mvar", 0.0) / base_mva
        if bus_type[k] in ("pv", "slack"):
            V_mag[k] = eg.vm_pu
        # V_ang[k] from va_degree (converted to radians)
        if bus_type[k] == "slack":
            V_ang[k] = np.deg2rad(eg.va_degree)

    return bus_type, P_spec, Q_spec, V_mag, V_ang


def start_angles(branches, bus_type, V_ang):
    """Starting angles (rad): every bus starts at the angle of its slack, minus the phase shifts
    of the transformers on the way there.

    With the slack at 0 degrees and no phase shifts this is the usual flat start. Starting at
    0 degrees when the slack is not at 0 can end in no solution, or in one that can't exist in
    practice, because the first iteration then sees an enormous power flow next to the slack.
    """
    neighbours = {}                          # bus -> (bus next to it, how much that bus lags)
    for br in branches:
        neighbours.setdefault(br.i, []).append((br.j, br.shift))
        neighbours.setdefault(br.j, []).append((br.i, -br.shift))

    angles = V_ang.copy()
    reached = [k for k, kind in enumerate(bus_type) if kind == "slack"]
    seen = set(reached)
    for k in reached:                        # the list grows while we walk outwards from the slack
        for other, lag in neighbours.get(k, []):
            if other not in seen:
                angles[other] = angles[k] - lag
                seen.add(other)
                reached.append(other)
    return angles


def q_limits(tables, idx, Q_load):
    """Lowest and highest Q that can be injected at each bus (pu), loads included.

    Injected Q = generator Q - load Q, so the limits of a bus are the sums of its generators'
    (and external grids') limits minus the Q of its loads. A bus without generators, or with
    an empty limit, has no limit (-inf, +inf).
    """
    base_mva = tables["Network"]["base_mva"][0]
    Q_min = np.zeros(len(idx))
    Q_max = np.zeros(len(idx))
    has_source = np.zeros(len(idx), dtype=bool)
    for table in ("Generator", "ExternalGrid"):
        for g in tables[table].itertuples():
            if is_on(g):
                k = idx[g.node]
                has_source[k] = True
                Q_min[k] += getattr(g, "min_q_mvar", np.nan) / base_mva
                Q_max[k] += getattr(g, "max_q_mvar", np.nan) / base_mva
    Q_min = np.where(has_source & ~np.isnan(Q_min), Q_min - Q_load, -np.inf)
    Q_max = np.where(has_source & ~np.isnan(Q_max), Q_max - Q_load, np.inf)
    return Q_min, Q_max


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        Ybus, Y_branch = build_ybus(tables, idx)
        base_mva = tables["Network"]["base_mva"][0]

        V = np.zeros(len(idx), dtype=complex)
        S_ref = np.zeros(len(idx), dtype=complex)
        for r in tables["Result_Node"].itertuples():
            k = idx[r.node]
            V[k] = r.vm_pu * np.exp(1j * np.deg2rad(r.va_degree))
            S_ref[k] = -(r.p_mw + 1j * r.q_mvar) / base_mva

        S = V * np.conj(Y_branch @ V)
        n = len(idx)
        print(case, "max error (pu):", np.abs(S - S_ref).max(),
              f"| Ybus: {Ybus.nnz} nonzeros of {n * n} ({Ybus.nnz / n ** 2:.1%})")

    tables = load_case(Path(__file__).parent.parent / "cases" / "json" / "ieee14.json")
    idx = bus_index(tables)
    bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
    print(bus_type)
    print("matches Node.bus_type:", bus_type == list(tables["Node"]["bus_type"]))
    print("Bus 2: P_spec =", P_spec[1], " V_mag =", V_mag[1])    