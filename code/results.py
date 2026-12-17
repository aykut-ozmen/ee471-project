import numpy as np
import pandas as pd


def total_losses(Y_branch, V_mag, V_ang, base_mva):
    """Total active and reactive power losses (MW, MVAr) in the network."""
    V = V_mag * np.exp(1j * V_ang)
    S = V * np.conj(Y_branch @ V)
    P_loss = np.sum(S.real) * base_mva
    Q_loss = np.sum(S.imag) * base_mva
    return P_loss, Q_loss


def branch_flows(tables, idx, branches, V_mag, V_ang):
    """Power, current and loading of every line and transformer, as a DataFrame in case order.

    branches: the list from network.branch_admittances (the four admittances of each branch).
    V_mag, V_ang (rad): voltages of all buses, NaN at the buses that were not solved.
    "from" is from_node / hv_node and "to" is to_node / lv_node. Powers are positive when they
    flow into the branch, so p_from + p_to is its loss. Branches that carry nothing have NaN.

        I_i = Yii * V_i + Yij * V_j         S_i = V_i * conj(I_i)
        I_j = Yji * V_i + Yjj * V_j         S_j = V_j * conj(I_j)
    """
    base_mva = tables["Network"]["base_mva"][0]
    base_kv = tables["Node"]["base_kv"].to_numpy(dtype=float)
    lines, trafos = tables["Line"], tables["Transformer"]
    n_lines = len(lines)

    # All branches at once: entry b of each array belongs to branches[b].
    i = np.array([br.i for br in branches], dtype=int)
    j = np.array([br.j for br in branches], dtype=int)
    Yii, Yij, Yji, Yjj = np.array([(br.Yii, br.Yij, br.Yji, br.Yjj) for br in branches],
                                  dtype=complex).reshape(-1, 4).T
    V = V_mag * np.exp(1j * V_ang)
    I_i = Yii * V[i] + Yij * V[j]                                # pu
    I_j = Yji * V[i] + Yjj * V[j]
    S_i = V[i] * np.conj(I_i) * base_mva                         # MVA
    S_j = V[j] * np.conj(I_j) * base_mva
    I_i_ka = np.abs(I_i) * base_mva / (np.sqrt(3) * base_kv[i])  # base current = S_base / (sqrt(3) V_base)
    I_j_ka = np.abs(I_j) * base_mva / (np.sqrt(3) * base_kv[j])

    # Put them in the rows of the output table: lines first, then transformers.
    row = np.array([br.row + (0 if br.table == "Line" else n_lines) for br in branches], dtype=int)

    def column(values):
        full = np.full(n_lines + len(trafos), np.nan)
        full[row] = values
        return full

    def both(line_column, trafo_column):
        return list(lines[line_column]) + list(trafos[trafo_column])

    i_from, i_to = column(I_i_ka), column(I_j_ka)

    # Loading in % of the rating. Line: the larger end current against max_i_ka.
    # Transformer: the larger winding current against its rated current, S_n / (sqrt(3) V_n).
    loading = np.full(n_lines + len(trafos), np.nan)
    if "max_i_ka" in lines.columns:
        rating = lines["max_i_ka"].to_numpy(dtype=float)
        rating = np.where(rating > 0, rating, np.nan)            # no rating given: no loading
        loading[:n_lines] = np.maximum(i_from[:n_lines], i_to[:n_lines]) / rating * 100
    sn = trafos["sn_mva"].to_numpy(dtype=float)
    i_hv_rated = sn / (np.sqrt(3) * trafos["vn_hv_kv"].to_numpy(dtype=float))
    i_lv_rated = sn / (np.sqrt(3) * trafos["vn_lv_kv"].to_numpy(dtype=float))
    loading[n_lines:] = np.maximum(i_from[n_lines:] / i_hv_rated, i_to[n_lines:] / i_lv_rated) * 100

    return pd.DataFrame({
        "branch": both("name", "name"),
        "kind": ["Line"] * n_lines + ["Transformer"] * len(trafos),
        "from_bus": both("from_node", "hv_node"),
        "to_bus": both("to_node", "lv_node"),
        "p_from_mw": column(S_i.real), "q_from_mvar": column(S_i.imag),
        "p_to_mw": column(S_j.real), "q_to_mvar": column(S_j.imag),
        "p_loss_mw": column((S_i + S_j).real), "q_loss_mvar": column((S_i + S_j).imag),
        "i_from_ka": i_from, "i_to_ka": i_to,
        "loading_percent": loading,
    })


def bus_table(idx, V_mag, V_ang):
    """Return a DataFrame with bus voltages and angles."""

    df = pd.DataFrame(index=idx.keys())
    df["vm_pu"] = V_mag
    df["va_degree"] = np.rad2deg(V_ang)
    return df


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from network import branch_admittances, bus_index, build_ybus, bus_data
    from solver import newton_raphson

    for case in ["ieee14", "ieee30", "ieee57", "ieee118", "ieee300"]:
        tables = load_case(Path(__file__).parent.parent / "cases" / "json" / f"{case}.json")
        idx = bus_index(tables)
        Ybus, Y_branch = build_ybus(tables, idx)
        bus_type, P_spec, Q_spec, V_mag, V_ang = bus_data(tables, idx)
        V_mag, V_ang, iters, converged, history, _ = newton_raphson(
            Ybus, bus_type, P_spec, Q_spec, V_mag, V_ang)

        base_mva = tables["Network"]["base_mva"][0]
        P_loss, Q_loss = total_losses(Y_branch, V_mag, V_ang, base_mva)

        # reference: sum of the branch losses in the result tables
        P_ref = tables["Result_Line"]["pl_mw"].sum() + tables["Result_Transformer"]["pl_mw"].sum()
        Q_ref = tables["Result_Line"]["ql_mvar"].sum() + tables["Result_Transformer"]["ql_mvar"].sum()

        print(f"{case}: P_loss = {P_loss:.3f} MW (ref {P_ref:.3f}), "
              f"Q_loss = {Q_loss:.3f} MVAr (ref {Q_ref:.3f})")

        # branch flows against the reference tables
        flows = branch_flows(tables, idx, branch_admittances(tables, idx), V_mag, V_ang)
        n_lines = len(tables["Line"])
        errors = []
        for mine, line_column, trafo_column in [
                ("p_from_mw", "p_from_mw", "p_hv_mw"), ("q_from_mvar", "q_from_mvar", "q_hv_mvar"),
                ("p_to_mw", "p_to_mw", "p_lv_mw"), ("q_to_mvar", "q_to_mvar", "q_lv_mvar"),
                ("i_from_ka", "i_from_ka", "i_hv_ka"), ("i_to_ka", "i_to_ka", "i_lv_ka"),
                ("loading_percent", "loading_percent", "loading_percent")]:
            ref = np.concatenate([tables["Result_Line"][line_column], tables["Result_Transformer"][trafo_column]])
            errors.append(f"{mine} {np.abs(flows[mine] - ref).max():.0e}")
        print("  flows, largest difference from the reference: " + ", ".join(errors))

        if case == "ieee14":
            print(bus_table(idx, V_mag, V_ang).round(4))