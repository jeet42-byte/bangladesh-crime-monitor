"""Study 1 analysis (protocol section 8). Aggregate outputs only - no institution names.

    python analyse.py results_1.csv [results_benchmark.csv]
      -> analysis/tables.md, analysis/regression.md, analysis/fig_*.png

RQ1  prevalence with Wilson 95% CIs by sector; chi-square (permutation p if
     expected counts < 5); pairwise 2x2 Fisher with Holm correction.
RQ2  logistic regression of `spoofable` on sector group, ownership, mail
     provider, domain type and hosting (Firth-penalised if separation);
     linear model of the email posture score.
RQ3  Bangladesh vs each neighbour on matched institutions (Fisher, Holm).
RQ5  DMARC report destinations by sector.
Domestic institutions only in RQ1/RQ2; foreign banks reported separately.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

OUT = Path(__file__).parent / "analysis"
SECTOR_GROUP = {"FIN-BANK": "finance", "FIN-MFS": "finance", "GOV-MIN": "government",
                "GOV-AGY": "government", "EDU-PUB": "education", "EDU-PRV": "education",
                "BENCH-FIN": "finance", "BENCH-GOV": "government", "BENCH-EDU": "education"}
MAIL_GROUP = {"google": "large_managed", "microsoft": "large_managed", "self_hosted": "self_hosted",
              "bd_government_mail": "bd_provider_or_govt", "bd_provider": "bd_provider_or_govt",
              "zoho": "other_foreign", "secure_gateway_foreign": "other_foreign",
              "other_foreign_or_unknown": "other_foreign", "none": "no_mail", "null_mx": "no_mail"}

# RQ3 matched Bangladeshi group, selected by the same rules as the benchmark
# (central bank + 10 largest banks by assets, 5 matched ministries, 10 top
# universities). [CHECK bank list against the latest Bangladesh Bank annual
# report and the university list against the ranking cited for neighbours.]
BD_MATCHED = {
    "bb.org.bd", "islamibankbd.com", "sonalibank.com.bd", "jb.com.bd", "agranibank.org",
    "dutchbanglabank.com", "bracbank.com", "pubalibangla.com", "thecitybank.com", "ebl.com.bd",
    "primebank.com.bd",
    "mof.gov.bd", "mhapsd.gov.bd", "mofa.gov.bd", "ictd.gov.bd", "hsd.gov.bd",
    "du.ac.bd", "buet.ac.bd", "northsouth.edu", "bracu.ac.bd", "juniv.edu", "ru.ac.bd",
    "cu.ac.bd", "sust.edu", "kuet.ac.bd", "daffodilvarsity.edu.bd",
}


def boolcol(s: pd.Series) -> pd.Series:
    return s.astype(str).str.lower().isin(["true", "1", "yes"])


def domain_type(d: str) -> str:
    d = d.lower()
    if d.endswith(".gov.bd"):
        return "gov.bd"
    if d.endswith((".ac.bd", ".edu.bd")):
        return "ac/edu.bd"
    if d.endswith(".bd"):
        return "other .bd"
    return "generic/foreign"


def ownership_group(o: str) -> str:
    o = (o or "").lower()
    if "foreign" in o:
        return "foreign"
    if o.startswith("public") or "state" in o:
        return "public"
    if "private" in o:
        return "private"
    return "mixed/other"


def prep(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    for c in ("spoofable", "spoofable_strict", "spoofable_lenient", "any_domain_spoofable",
              "spoofable_web_domain", "https_ok", "cert_valid", "accepts_legacy_tls", "hsts",
              "dnssec_valid", "dkim_found", "has_mx", "reports_leave_bd", "http_redirects_to_https",
              "legacy_tls_testable", "https_reachable_any"):
        if c in df:
            df[c] = boolcol(df[c])
    df["sector_group"] = df["sector"].map(SECTOR_GROUP)
    df["mail_group"] = df["mail_provider"].map(MAIL_GROUP).fillna("other_foreign")
    df["domain_type"] = df["email_domain"].fillna(df["domain"]).map(domain_type)
    df["ownership_group"] = df["ownership"].map(ownership_group)
    df["free_webmail"] = df.get("contact_uses_free_mail", pd.Series("", index=df.index)).astype(str).eq("yes")
    return df


def wilson(k: int, n: int) -> str:
    if n == 0:
        return "–"
    lo, hi = proportion_confint(k, n, method="wilson")
    return f"{k}/{n} ({k / n:.0%}; 95% CI {lo:.0%}–{hi:.0%})"


def chi2_or_perm(tab: pd.DataFrame, reps: int = 20000, seed: int = 2026) -> tuple[float, float, str]:
    chi2, p, _, exp = stats.chi2_contingency(tab, correction=False)
    if (exp < 5).any():
        rng = np.random.default_rng(seed)
        rows = np.repeat(np.arange(tab.shape[0]), tab.sum(axis=1).astype(int))
        cols = np.repeat(np.arange(tab.shape[1]), tab.sum(axis=0).astype(int))
        hits = 0
        for _ in range(reps):
            t = np.zeros(tab.shape)
            np.add.at(t, (rows, rng.permutation(cols)), 1)
            if stats.chi2_contingency(t + 1e-9, correction=False)[0] >= chi2 - 1e-12:
                hits += 1
        return chi2, (hits + 1) / (reps + 1), "permutation"
    return chi2, p, "asymptotic"


# ---------------------------------------------------------------------------
# Firth-penalised logistic regression (used only if ordinary ML separates)
# ---------------------------------------------------------------------------
def firth_logit(X: np.ndarray, y: np.ndarray, iters: int = 100, tol: float = 1e-8):
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ beta))
        W = p * (1 - p)
        XtWX = X.T @ (X * W[:, None])
        inv = np.linalg.pinv(XtWX)
        h = np.einsum("ij,jk,ik->i", X * np.sqrt(W)[:, None], inv, X * np.sqrt(W)[:, None])
        U = X.T @ (y - p + h * (0.5 - p))
        step = inv @ U
        beta += step
        if np.max(np.abs(step)) < tol:
            break
    se = np.sqrt(np.diag(inv))
    return beta, se


FULL = ("y ~ C(sector_group, Treatment('education')) + C(ownership_group, Treatment('public'))"
        " + C(mail_group, Treatment('self_hosted')) + C(domain_type) + C(hosting)")
# Pre-registered remedy: domain type is largely determined by sector (.gov.bd,
# .ac.bd), so if any VIF >= 5 the main model drops it and the full model is
# reported as a sensitivity analysis.
REDUCED = FULL.replace(" + C(domain_type)", "")


def max_vif(formula: str, d: pd.DataFrame) -> float:
    import patsy
    from statsmodels.stats.outliers_influence import variance_inflation_factor
    _, X = patsy.dmatrices(formula, d, return_type="dataframe")
    return max(variance_inflation_factor(X.values, i) for i, c in enumerate(X.columns) if c != "Intercept")


def fit_logit(formula: str, d: pd.DataFrame, title: str) -> str:
    import patsy
    import statsmodels.formula.api as smf
    method = "maximum likelihood"
    try:
        m = smf.logit(formula, data=d).fit(disp=False, maxiter=200)
        params, bse, pvals = m.params, m.bse, m.pvalues
        if (bse > 10).any() or not np.isfinite(bse).all():
            raise ValueError("separation")
        fit = f"pseudo-R² (McFadden) = {m.prsquared:.3f}; LLR p = {m.llr_pvalue:.4f}"
    except Exception:  # separation or non-convergence -> Firth
        method = "Firth penalised likelihood (separation in ML fit)"
        yv, X = patsy.dmatrices(formula, d, return_type="dataframe")
        b, se = firth_logit(X.values, yv.values.ravel())
        params, bse = pd.Series(b, X.columns), pd.Series(se, X.columns)
        pvals = pd.Series(2 * stats.norm.sf(np.abs(b / se)), X.columns)
        fit = "Firth fit (pseudo-R² not reported)"
    out = [f"### {title}\n", f"Estimation: {method}. {fit}. Max VIF = {max_vif(formula, d):.2f}.\n",
           "| Term | OR | 95% CI | p |", "|---|---|---|---|"]
    for term in params.index:
        if term == "Intercept":
            continue
        orr = np.exp(params[term]); lo = np.exp(params[term] - 1.96 * bse[term]); hi = np.exp(params[term] + 1.96 * bse[term])
        out.append(f"| {term} | {orr:.2f} | {lo:.2f}–{hi:.2f} | {pvals[term]:.3f} |")
    return "\n".join(out)


def regression(df: pd.DataFrame) -> str:
    import statsmodels.formula.api as smf

    d = df[df["analysis_group"].fillna("domestic").eq("domestic")].copy()
    d["y"] = d["spoofable"].astype(int)
    lines = [f"## RQ2: logistic regression of *spoofable* (domestic institutions, n = {len(d)})\n"]
    v_full = max_vif(FULL, d)
    if v_full >= 5:
        lines.append(f"Full model max VIF = {v_full:.2f} (≥ 5), so, as pre-registered, the **main model omits "
                     "domain type**; the full model is a sensitivity analysis.\n")
        lines.append(fit_logit(REDUCED, d, "Main model (without domain type)"))
        lines.append("")
        lines.append(fit_logit(FULL, d, "Sensitivity: full model"))
        main = REDUCED
    else:
        lines.append(fit_logit(FULL, d, "Main model"))
        main = FULL
    ols = smf.ols(main.replace("y ~", "email_score ~"), data=d).fit()
    lines.append(f"\nSecondary - linear model of the email posture score (main-model predictors): "
                 f"R² = {ols.rsquared:.3f}, n = {int(ols.nobs)}.")
    return "\n".join(lines)


def rq1(df: pd.DataFrame) -> str:
    dom = df[df["analysis_group"].fillna("domestic").eq("domestic")]
    L = [f"## RQ1: prevalence (domestic institutions, n = {len(dom)})\n",
         f"**Spoofable overall:** {wilson(dom.spoofable.sum(), len(dom))}  ",
         f"strict definition: {wilson(dom.spoofable_strict.sum(), len(dom))}; "
         f"lenient: {wilson(dom.spoofable_lenient.sum(), len(dom))}; "
         f"any of the institution's domains: {wilson(dom.any_domain_spoofable.sum(), len(dom))}\n",
         "| Sector | n | Spoofable | No DMARC | p=none | HTTPS valid cert | Legacy TLS accepted | DNSSEC valid | Free webmail in contacts |",
         "|---|---|---|---|---|---|---|---|---|"]
    for sec, g in dom.groupby("sector"):
        n = len(g)
        L.append(f"| {sec} | {n} | {wilson(g.spoofable.sum(), n)} | {(g.dmarc_count == 0).sum()} | "
                 f"{(g.p == 'none').sum()} | {(g.https_ok & g.cert_valid.fillna(False)).sum()} | "
                 f"{g.accepts_legacy_tls.sum()} | {g.dnssec_valid.sum()} | {g.free_webmail.sum()} |")
    tab = pd.crosstab(dom.sector_group, dom.spoofable)
    chi2, p, kind = chi2_or_perm(tab.values)
    L.append(f"\nSpoofable × sector group: χ² = {chi2:.2f}, p = {p:.4f} ({kind}).\n")
    groups = sorted(dom.sector_group.dropna().unique())
    pairs, ps = [], []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            a, b = dom[dom.sector_group == groups[i]], dom[dom.sector_group == groups[j]]
            t = [[a.spoofable.sum(), (~a.spoofable).sum()], [b.spoofable.sum(), (~b.spoofable).sum()]]
            orr, pp = stats.fisher_exact(t)
            pairs.append(f"{groups[i]} vs {groups[j]}: OR = {orr:.2f}")
            ps.append(pp)
    if ps:
        adj = multipletests(ps, method="holm")[1]
        L.append("Pairwise (Fisher exact, Holm-adjusted): " + "; ".join(f"{s}, p_adj = {q:.4f}" for s, q in zip(pairs, adj)) + "\n")
    # H1 directional summary
    fin, edu = dom[dom.sector_group == "finance"], dom[dom.sector_group == "education"]
    L.append(f"**H1** finance spoofable {fin.spoofable.mean():.0%} vs education {edu.spoofable.mean():.0%}.\n")
    # H3 within-sector ownership
    for grp, g in dom.groupby("sector_group"):
        pub, prv = g[g.ownership_group == "public"], g[g.ownership_group == "private"]
        if len(pub) and len(prv):
            t = [[prv.spoofable.sum(), (~prv.spoofable).sum()], [pub.spoofable.sum(), (~pub.spoofable).sum()]]
            orr, pp = stats.fisher_exact(t)
            L.append(f"**H3 ({grp})** private {prv.spoofable.mean():.0%} (n={len(prv)}) vs public "
                     f"{pub.spoofable.mean():.0%} (n={len(pub)}); OR = {orr:.2f}, p = {pp:.4f}.")
    foreign = df[df["analysis_group"].fillna("").str.startswith("foreign")]
    if len(foreign):
        L.append(f"\nForeign banks (reported separately): spoofable {wilson(foreign.spoofable.sum(), len(foreign))}.")
    L.append("\n### Mail provider and report destinations (RQ5)\n")
    L.append(pd.crosstab(dom.mail_group, dom.spoofable, margins=True).to_markdown())
    dmarc = dom[dom.rua.fillna("").ne("") | dom.ruf.fillna("").ne("")]
    L.append(f"\nDomains sending DMARC reports outside Bangladesh: {wilson(dmarc.reports_leave_bd.sum(), len(dmarc))} "
             f"of domains with reporting.\n")
    L.append(pd.crosstab(dmarc.sector_group, dmarc.reports_leave_bd).to_markdown())
    return "\n".join(L)


def rq3(bd: pd.DataFrame, bench_path: str) -> str:
    b = prep(bench_path)
    m = bd[bd.domain.isin(BD_MATCHED)].assign(country="BD")
    allc = pd.concat([m, b])
    L = [f"## RQ3: regional benchmark (matched institutions; BD n = {len(m)})\n",
         "| Country | n | Spoofable |", "|---|---|---|"]
    for c, g in allc.groupby("country"):
        L.append(f"| {c} | {len(g)} | {wilson(g.spoofable.sum(), len(g))} |")
    ps, labels = [], []
    for c, g in b.groupby("country"):
        t = [[m.spoofable.sum(), (~m.spoofable).sum()], [g.spoofable.sum(), (~g.spoofable).sum()]]
        orr, pp = stats.fisher_exact(t)
        labels.append(f"BD vs {c}: OR = {orr:.2f}")
        ps.append(pp)
    adj = multipletests(ps, method="holm")[1]
    L.append("\nFisher exact, Holm-adjusted: " + "; ".join(f"{l}, p_adj = {q:.4f}" for l, q in zip(labels, adj)))
    fin = allc[allc.sector_group == "finance"].groupby("country").spoofable.mean()
    L.append(f"\n**H4** central bank + top banks spoofable share by country: "
             + ", ".join(f"{k} {v:.0%}" for k, v in fin.items())
             + f"; regional median (excl. BD) = {fin.drop('BD', errors='ignore').median():.0%}.")
    return "\n".join(L)


def figures(df: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    dom = df[df["analysis_group"].fillna("domestic").eq("domestic")]
    order = ["FIN-BANK", "FIN-MFS", "GOV-MIN", "GOV-AGY", "EDU-PUB", "EDU-PRV"]
    rows = []
    for s in order:
        g = dom[dom.sector == s]
        if len(g):
            lo, hi = proportion_confint(g.spoofable.sum(), len(g), method="wilson")
            rows.append((s, g.spoofable.mean(), lo, hi, len(g)))
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ys = range(len(rows))
    ax.barh(list(ys), [r[1] * 100 for r in rows], color="#3b6ea5")
    ax.errorbar([r[1] * 100 for r in rows], list(ys),
                xerr=[[ (r[1] - r[2]) * 100 for r in rows], [(r[3] - r[1]) * 100 for r in rows]],
                fmt="none", ecolor="#222", capsize=3, lw=1)
    ax.set_yticks(list(ys), [f"{r[0]} (n={r[4]})" for r in rows])
    ax.invert_yaxis(); ax.set_xlim(0, 100); ax.set_xlabel("Spoofable domains (%), Wilson 95% CI")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(OUT / "fig_spoofable_by_sector.png", dpi=300); plt.close(fig)
    comps = {"DMARC enforced": ~dom.spoofable, "SPF -all/~all": dom.spf_all.isin(["-all", "~all"]),
             "DKIM found": dom.dkim_found, "DNSSEC valid": dom.dnssec_valid,
             "HTTPS valid cert": dom.https_ok & dom.cert_valid.fillna(False),
             "No legacy TLS": ~dom.accepts_legacy_tls, "HSTS": dom.hsts}
    mat = pd.DataFrame({k: v.groupby(dom.sector).mean() for k, v in comps.items()}).reindex(order).dropna(how="all")
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    im = ax.imshow(mat.values * 100, cmap="Blues", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(mat.shape[1]), mat.columns, rotation=30, ha="right"); ax.set_yticks(range(mat.shape[0]), mat.index)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            v = mat.values[i, j] * 100
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=8, color="white" if v > 60 else "black")
    fig.colorbar(im, ax=ax, label="% of domains"); fig.tight_layout()
    fig.savefig(OUT / "fig_controls_by_sector.png", dpi=300); plt.close(fig)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    df = prep(sys.argv[1])
    parts = ["# Study 1 results (aggregate; generated by analyse.py)\n", rq1(df)]
    if len(sys.argv) > 2:
        parts.append(rq3(df, sys.argv[2]))
    (OUT / "tables.md").write_text("\n\n".join(parts), encoding="utf-8")
    (OUT / "regression.md").write_text(regression(df), encoding="utf-8")
    figures(df)
    print("wrote", OUT / "tables.md", OUT / "regression.md", "and figures")


if __name__ == "__main__":
    main()
