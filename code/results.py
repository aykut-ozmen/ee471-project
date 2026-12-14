import numpy as np
import pandas as pd


def total_losses(Y_branch, V_mag, V_ang, base_mva):
    """Total active and reactive power losses (MW, MVAr) in the network."""
    V = V_mag * np.exp(1j * V_ang)
    S = V * np.conj(Y_branch @ V)
    P_loss = np.sum(S.real) * base_mva
    Q_loss = np.sum(S.imag) * base_mva
    return P_loss, Q_loss


def bus_table(idx, V_mag, V_ang):
    """Return a DataFrame with bus voltages and angles."""

    df = pd.DataFrame(index=idx.keys())
    df["vm_pu"] = V_mag
    df["va_degree"] = np.rad2deg(V_ang)
    return df


if __name__ == "__main__":
    from pathlib import Path
    from case_io import load_case
    from network import bus_index, build_ybus, bus_data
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

        if case == "ieee14":
            print(bus_table(idx, V_mag, V_ang).round(4))