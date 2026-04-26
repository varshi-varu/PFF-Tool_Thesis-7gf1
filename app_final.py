"""
PFFF v12 — NHAI DPR Forensic Auditor (FINAL)
=============================================
Combines: Gemini's clean UX structure + Claude's correct math + all bug fixes

FILE SETUP (3 files in same folder):
  pfff_engine.py   ← fixed engine (no main() on import, Agg backend)
  app.py           ← this file
  requirements.txt ← numpy scipy pandas matplotlib plotly openpyxl streamlit

DEPLOY: share.streamlit.io → GitHub → pick app.py
LOCAL:  pip install streamlit plotly openpyxl && streamlit run app.py

BUGS FIXED vs previous versions:
  - Engine no longer runs main() on import (3 min delay fixed)
  - FIRR/Equity histograms show correctly or display "N/A" message
  - dpr_firr=None vs 0.0 handled (100% FI bug fixed)
  - Charts always visible — not dependent on session state timing
  - OUT_DIR auto-detects Colab vs local
  - Zero-stress shows visual comparison, not just a text banner
"""

import streamlit as st
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import io, json

# ── ENGINE IMPORT ─────────────────────────────────────────────────────────────
try:
    from pfff_engine import (
        PROJECTS, MODES, HURDLES,
        compute_scn, run_mcs, simulate_mode,
        spearman_tornado, rcf_acid_test, eirr_iter,
        fi_color, verdict,
    )
except ImportError as e:
    st.error(f"**pfff_engine.py not found.** Place it in the same folder as app.py.\n\n`{e}`")
    st.stop()

# ── PAGE CONFIG ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="PFFF v12 | NHAI Auditor",
    page_icon="🏛️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.block-container{padding-top:2rem}
.big-metric{background:#f8f9fa;border-radius:10px;padding:22px 14px;
  border-left:10px solid;text-align:center;margin-bottom:12px}
.big-metric-val{font-size:3.2rem;font-weight:800;margin:0;line-height:1.1}
.big-metric-lbl{font-size:1rem;color:#6c757d;font-weight:600;margin-bottom:6px}
.big-metric-sub{font-size:.8rem;color:#adb5bd;margin:2px 0 0 0}
.sechdr{font-weight:700;font-size:1rem;border-bottom:2px solid #0D6EFD;
  padding-bottom:3px;margin:14px 0 8px 0}
.infob{background:#e8f4fd;border-left:4px solid #0D6EFD;border-radius:6px;
  padding:10px 14px;font-size:.88rem;margin:6px 0}
.warnb{background:#FFF3CD;border-left:4px solid #856404;border-radius:6px;
  padding:10px 14px;font-size:.88rem;margin:6px 0}
.swcard{background:#fff;border:1px solid #dee2e6;border-radius:8px;
  padding:14px;margin:4px 0;border-top:4px solid}
</style>
""", unsafe_allow_html=True)

# ── HELPERS ───────────────────────────────────────────────────────────────────
def _c(fi): return "#198754" if fi<25 else "#856404" if fi<50 else "#842029"
def _b(fi): return "#D1E7DD" if fi<25 else "#FFF3CD" if fi<50 else "#F8D7DA"
def _v(fi): return "GREEN — Approve" if fi<25 else "AMBER — Conditional" if fi<50 else "RED — Return DPR"

# ── SIMULATION CACHE ──────────────────────────────────────────────────────────
@st.cache_data(show_spinner=False)
def run_sim(pj:str, mode:str, n:int):
    p=json.loads(pj); scn=compute_scn(p); samp=run_mcs(p,scn,n)
    res=simulate_mode(p,scn,samp,mode,n)
    torn=spearman_tornado(p,scn,samp,res["eirr_arr"])
    rcf=rcf_acid_test(p,scn,samp,res["fi_p"])
    return res,scn,samp,torn,rcf

@st.cache_data(show_spinner=False)
def run_zero(pj:str):
    p=json.loads(pj); scn=compute_scn(p)
    return eirr_iter(p,scn,p["civil_cr"],0.,p["yr1_aadt"],p["growth"],1.,1.)*100

@st.cache_data(show_spinner=False)
def run_zs_sim(pj:str, n:int):
    """MCS under zero-stress conditions → produces spike histogram."""
    p=json.loads(pj); scn=compute_scn(p)
    zscn=dict(scn); zscn.update({"v05_mean_mult":1.,"v05_sigma":.001,"v07_ps":0.,
                                   "muA":p["yr1_aadt"],"sA":p["yr1_aadt"]*.001,"w2":0.})
    samp=run_mcs(p,zscn,n); res=simulate_mode(p,zscn,samp,p["dpr_mode"],n)
    return res["eirr_arr"]*100

@st.cache_data(show_spinner=False)
def run_all_modes(pj:str, n:int):
    p=json.loads(pj); scn=compute_scn(p); samp=run_mcs(p,scn,n)
    return {m: simulate_mode(p,scn,samp,m,n)["fi_p"] for m in MODES}

# ── SWITCHING VALUES ──────────────────────────────────────────────────────────
def sw_values(p):
    dpr=p["dpr_eirr"]; buf=dpr-12.
    cs=p["cost_sens"]; ts=p["traf_sens"]; yr1=p["yr1_aadt"]
    c_sw  = buf/cs if cs>0 else 9999
    t_sw  = 1+(-buf)/(100*ts) if ts>0 else 9999
    d_sw  = buf/(dpr*.025/12) if dpr>.1 else 9999
    return {"buf":buf,"c_sw":c_sw,"c_sw_cr":p["civil_cr"]*(1+c_sw/100),
            "c_alert":c_sw*.8,"t_sw":t_sw,"t_sw_aadt":yr1*t_sw,
            "t_alert_aadt":yr1*(1+(-buf*.8)/(100*ts)) if ts>0 else yr1,
            "d_sw":d_sw,"d_alert":d_sw*.8}

def oat(p, scn):
    out={}
    for l in [-30,-20,-10,0,10,20,30]:
        m=1+l/100
        out[l]=(
            eirr_iter(p,scn,p["civil_cr"]*m,0,p["yr1_aadt"],p["growth"],1.,1.)*100,
            eirr_iter(p,scn,p["civil_cr"],0,p["yr1_aadt"]*m,p["growth"],1.,1.)*100,
        )
    return out

# ── HISTOGRAM BUILDER ─────────────────────────────────────────────────────────
def hist_fig(arr, hurdle, color, title, dpr_val=None, subtitle=""):
    valid = arr[~np.isnan(arr)]*100 if arr is not None else np.array([])
    if len(valid) < 10:
        fig=go.Figure()
        fig.add_annotation(text=f"<b>{title}</b><br><br>Not applicable<br>for {sim_mode} mode<br><br>"
                           "<i>Check 'Has FIRR' in sidebar<br>to enable for HAM/BOT</i>",
                           xref="paper",yref="paper",x=.5,y=.5,showarrow=False,
                           font=dict(size=12,color="#6c757d"),align="center")
        fig.update_layout(height=400,plot_bgcolor="#FAFAFA",paper_bgcolor="#FAFAFA",
                          xaxis_visible=False,yaxis_visible=False,
                          shapes=[dict(type="rect",xref="paper",yref="paper",
                                       x0=0,y0=0,x1=1,y1=1,
                                       line=dict(color="#dee2e6",width=1.5))])
        return fig
    fi_v=np.sum(valid<hurdle*100)/len(valid)*100
    p20=np.percentile(valid,20); p50=np.percentile(valid,50); p80=np.percentile(valid,80)
    fig=go.Figure()
    fig.add_vrect(x0=min(valid)-5,x1=hurdle*100,fillcolor="rgba(255, 0, 0, 0.07)",line_width=0,
                  annotation_text="FAIL zone",annotation_position="top left",
                  annotation_font_color="#DC354555",annotation_font_size=9)
    fig.add_trace(go.Histogram(x=valid,nbinsx=55,marker_color=color,
                               marker_line=dict(color="white",width=.3),opacity=.85,
                               name="Simulated",hovertemplate="IRR: %{x:.1f}%<br>Count: %{y}<extra></extra>"))
    fig.add_vline(x=hurdle*100,line_dash="dash",line_color="#DC3545",line_width=2.5)
    fig.add_trace(go.Scatter(x=[None],y=[None],mode="lines",
                              line=dict(color="#DC3545",dash="dash",width=2),
                              name=f"Hurdle {hurdle*100:.0f}%"))
    if dpr_val:
        fig.add_vline(x=dpr_val,line_dash="dot",line_color="#212529",line_width=2)
        fig.add_trace(go.Scatter(x=[None],y=[None],mode="lines",
                                  line=dict(color="#212529",dash="dot",width=2),
                                  name=f"DPR {dpr_val:.1f}%"))
    for pv,pn,pc in [(p20,"P20","#FFC107"),(p50,"P50","#0D6EFD"),(p80,"P80","#198754")]:
        fig.add_vline(x=pv,line_dash="longdash",line_color=pc,line_width=1.3)
        fig.add_trace(go.Scatter(x=[None],y=[None],mode="lines",
                                  line=dict(color=pc,dash="longdash",width=1.5),
                                  name=f"{pn}: {pv:.1f}%"))
    fig.add_annotation(text=f"<b>FI = {fi_v:.1f}%</b><br>{_v(fi_v).split('—')[0].strip()}",
                        xref="paper",yref="paper",x=.02,y=.97,showarrow=False,align="left",
                        bgcolor=_b(fi_v),bordercolor=_c(fi_v),borderwidth=1.5,borderpad=5,
                        font=dict(size=12,color=_c(fi_v)))
    fig.update_layout(
        title=dict(text=f"<b>{title}</b><br><sup>{subtitle}</sup>",font=dict(size=13)),
        height=420,plot_bgcolor="#FAFAFA",paper_bgcolor="white",bargap=.04,
        showlegend=True,
        legend=dict(orientation="v",x=1.01,y=1,bgcolor="white",
                    bordercolor="#dee2e6",borderwidth=1,font=dict(size=9.5)),
        margin=dict(l=45,r=160,t=65,b=45),
        xaxis=dict(title="IRR (%)",gridcolor="#EEEEEE",zeroline=True,zerolinecolor="#ddd"),
        yaxis=dict(title="Count",gridcolor="#EEEEEE"),
    )
    return fig

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SIDEBAR
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
with st.sidebar:
    st.markdown("## 🏛️ PFFF v12")
    st.caption("NHAI DPR Forensic Auditor")
    st.divider()

    tmpl=st.selectbox("Load Project",list(PROJECTS.keys()),
                      format_func=lambda c:f"[{c}] {PROJECTS[c]['name'][:32]}")
    if st.button("📂 Initialize Project",use_container_width=True):
        st.session_state["p"]=dict(PROJECTS[tmpl])
        st.session_state["ran"]=False
        st.cache_data.clear()
    if "p" not in st.session_state:
        st.session_state["p"]=dict(PROJECTS["P3"])
    p=st.session_state["p"]

    st.divider()
    n_iter=st.select_slider("Iterations",[1000,2000,5000,10000],value=5000)
    sim_mode=st.selectbox("Simulate as Mode",MODES,
                           index=MODES.index(p.get("dpr_mode","EPC")))

    st.markdown("**🟢 Zero-Stress Mode**")
    show_zs=st.toggle("Show calibration proof",
                       help="Proves model returns DPR EIRR when fed consultant inputs exactly")
    st.divider()

    with st.expander("📈 DPR IRR Inputs",expanded=True):
        p["dpr_eirr"]=st.number_input("DPR EIRR (%)",value=float(p["dpr_eirr"]),step=.1)
        p["cost_sens"]=st.number_input("Cost Sensitivity",value=float(p.get("cost_sens",.15)),step=.01,
                                        help="(EIRR - EIRR_at_cost+15%) / 15 — from DPR table")
        p["traf_sens"]=st.number_input("Traffic Sensitivity",value=float(p.get("traf_sens",.20)),step=.01,
                                        help="(EIRR - EIRR_at_ben-15%) / 15 — from DPR table")
        st.caption("FIRR / Equity (HAM & BOT only)")
        has_firr=st.checkbox("Has FIRR",value=bool(p.get("dpr_firr")))
        if has_firr:
            p["dpr_firr"]=st.number_input("DPR FIRR (%)",value=float(p.get("dpr_firr") or 12.),step=.1)
        else:
            p["dpr_firr"]=None
        has_eq=st.checkbox("Has Equity IRR",value=bool(p.get("dpr_eq")))
        if has_eq:
            p["dpr_eq"]=st.number_input("DPR Equity IRR (%)",value=float(p.get("dpr_eq") or 15.),step=.1)
        else:
            p["dpr_eq"]=None

    with st.expander("🏗️ SCN Conditioners",expanded=True):
        p["la_pct"]=st.slider("LA% at DPR",0,100,int(p.get("la_pct",50)),
                               help="LA% determines delay regime probability")
        p["geotech"]=st.select_slider("Geotech",["DESKTOP","PARTIAL","COMPLETE"],
                                       value=p.get("geotech","PARTIAL"))
        p["contractor"]=st.select_slider("Contractor",["STRESSED","ADEQUATE","STRONG"],
                                          value=p.get("contractor","ADEQUATE"))
        p["community"]=st.select_slider("Community Risk",
                                         ["LOW","LOW_MEDIUM","MEDIUM","HIGH","EXTREME"],
                                         value=p.get("community","MEDIUM"))
        p["forest_clr"]=st.selectbox("Forest",
                                      ["NONE","CLEARED","EIA_PENDING","NOT_APPLIED","PENDING","STAGE_II","BLOCKED"],
                                      index=["NONE","CLEARED","EIA_PENDING","NOT_APPLIED","PENDING","STAGE_II","BLOCKED"].index(
                                          p.get("forest_clr","NONE")))

    with st.expander("📊 Traffic & Costs",expanded=False):
        p["civil_cr"]=st.number_input("Civil Cost ₹Cr",value=float(p["civil_cr"]),step=10.)
        p["la_cr"]=st.number_input("LA Cost ₹Cr",value=float(p["la_cr"]),step=10.)
        p["yr1_aadt"]=st.number_input("Year-1 AADT (DPR forecast)",value=int(p["yr1_aadt"]))
        p["base_aadt"]=st.number_input("Base AADT",value=int(p["base_aadt"]))
        p["growth"]=st.number_input("Growth Rate",value=float(p.get("growth",.065)),step=.005)
        p["dpr_yr"]=st.number_input("DPR Year",value=int(p.get("dpr_yr",2020)),step=1)
        p["survey_yr"]=st.number_input("Survey Year",value=int(p.get("survey_yr",2019)),step=1)
        p["scale_cr"]=p["civil_cr"]
        p["terrain"]=st.selectbox("Terrain",["PLAIN","ROLLING","COASTAL_ROLLING","HILLY","MIXED_MOUNTAIN","MOUNTAIN"],
                                   index=["PLAIN","ROLLING","COASTAL_ROLLING","HILLY","MIXED_MOUNTAIN","MOUNTAIN"].index(
                                       p.get("terrain","PLAIN")))
        p["crossings"]=st.selectbox("Crossings",["LOW","MODERATE","HIGH","VERY_HIGH"],
                                     index=["LOW","MODERATE","HIGH","VERY_HIGH"].index(p.get("crossings","LOW")))
        p["network"]=st.selectbox("Network",["STANDALONE","FEEDER","CORRIDOR_LINK"],
                                   index=["STANDALONE","FEEDER","CORRIDOR_LINK"].index(p.get("network","FEEDER")))
        p["proj_type"]=st.selectbox("Type",["GREENFIELD","BROWNFIELD"],
                                     index=["GREENFIELD","BROWNFIELD"].index(p.get("proj_type","GREENFIELD")))
        p["survey_indep"]=st.checkbox("Independent Survey",value=bool(p.get("survey_indep",False)))
        p["forest_pct"]=st.number_input("Forest Area %",value=float(p.get("forest_pct",0.)))
        act_on=st.checkbox("Has Actual AADT",value="actual_aadt" in p)
        if act_on:
            p["actual_aadt"]=st.number_input("Actual AADT",value=int(p.get("actual_aadt",p["yr1_aadt"])))
        elif "actual_aadt" in p:
            del p["actual_aadt"]

    st.session_state["p"]=p

    if st.button("🚀 EXECUTE FORENSIC AUDIT",type="primary",use_container_width=True):
        st.session_state["ran"]=True
        st.cache_data.clear()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# MAIN AREA — LANDING (before run)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
if not st.session_state.get("ran",False):
    st.title("🏛️ PFFF v12 — NHAI DPR Forensic Auditor")
    st.markdown("""
    ### Probabilistic Feasibility Fragility Framework

    This tool stress-tests a DPR consultant's stated EIRR against **10,000 realistic scenarios**
    calibrated from Indian CAG audit data. The output is a **Fragility Index (FI)** —
    the probability that the approval decision reverses under realistic uncertainty.

    ---
    """)
    c1,c2,c3=st.columns(3)
    for col,(icon,lbl,desc,ex) in zip([c1,c2,c3],[
        ("🟢","GREEN — FI < 25%","EIRR robust. Approve with standard conditions.",
         "P3 NH-66 Kerala (EPC): FI=11% — 47% EIRR has 35pp buffer"),
        ("🟡","AMBER — FI 25–50%","Conditional approval. Stage 2 RCF triggered.",
         "P2 CPRR TN (EPC): FI=50% — thin 3.65pp buffer"),
        ("🔴","RED — FI > 50%","Return DPR. Assumptions must be perfect to pass.",
         "P1 Chitrakoot (HAM): FI=99% — only 1.22pp buffer"),
    ]):
        col.markdown(f"**{icon} {lbl}**\n\n{desc}\n\n*Example: {ex}*")
    st.markdown("""
    ---
    **How to use:** Select a project template → adjust inputs → click **EXECUTE FORENSIC AUDIT**

    **P10 / P50 / P80 explained:**
    - P50 = median: in 50% of realistic futures, EIRR exceeds this value
    - P20 = only 1-in-5 futures performs *worse* than this (adverse scenario)
    - P80 = only 1-in-5 futures performs *better* than this (optimistic scenario)
    - FI = fraction of iterations where EIRR falls below 12%
    """)
    st.stop()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SIMULATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
p_json=json.dumps(p,default=str)
with st.spinner(f"Running {n_iter:,} Monte Carlo iterations…"):
    res,scn,samp,tornado,rcf = run_sim(p_json,sim_mode,n_iter)
    zs_eirr = run_zero(p_json)
    zs_arr  = run_zs_sim(p_json,min(n_iter,2000))

ep=res["eirr_arr"]*100; fi=res["fi_p"]
p50=np.percentile(ep,50); p20=np.percentile(ep,20); p80=np.percentile(ep,80)
sw=sw_values(p); oat_data=oat(p,scn)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# HEADER
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
hc1,hc2=st.columns([4,1])
with hc1:
    st.markdown(f"# 🏛️ {p['name']}")
    tag=f" (DPR mode: {p['dpr_mode']})" if sim_mode!=p["dpr_mode"] else ""
    st.caption(f"Simulating as **{sim_mode}**{tag} | {n_iter:,} iterations | Survey age at DPR: **{scn['survey_age']} yr**")
with hc2:
    st.markdown(f"""<div style='background:{_b(fi)};border-left:6px solid {_c(fi)};
    border-radius:10px;padding:16px;text-align:center'>
    <div style='font-size:2.4rem;font-weight:800;color:{_c(fi)};line-height:1'>{fi:.1f}%</div>
    <div style='font-size:.9rem;font-weight:700;color:{_c(fi)}'>{_v(fi)}</div>
    <div style='font-size:.75rem;color:#6c757d'>Fragility Index</div>
    </div>""",unsafe_allow_html=True)

# ── METRIC CARDS ──────────────────────────────────────────────────────────────
k1,k2,k3,k4,k5=st.columns(5)
def kcard(lbl,val,sub,c):
    return f"<div class='big-metric' style='border-left-color:{c}'><p class='big-metric-lbl'>{lbl}</p><p class='big-metric-val' style='color:{c}'>{val}</p><p class='big-metric-sub'>{sub}</p></div>"
k1.markdown(kcard("FI — EIRR",f"{res['fi_eirr']:.1f}%","Hurdle: 12%",_c(res["fi_eirr"])),unsafe_allow_html=True)
fi_f=f"{res['fi_firr']:.1f}%" if not np.isnan(res["fi_firr"]) else "N/A"
k2.markdown(kcard("FI — FIRR",fi_f,"Hurdle: 10%",_c(res["fi_firr"]) if not np.isnan(res["fi_firr"]) else "#adb5bd"),unsafe_allow_html=True)
fi_e=f"{res['fi_eq']:.1f}%" if not np.isnan(res["fi_eq"]) else "N/A"
eh=res.get("hurdle_eq")
k3.markdown(kcard("FI — Equity",fi_e,f"Hurdle: {eh*100:.0f}%" if eh else "N/A",_c(res["fi_eq"]) if not np.isnan(res["fi_eq"]) else "#adb5bd"),unsafe_allow_html=True)
k4.markdown(kcard("P50 EIRR",f"{p50:.1f}%",f"DPR: {p['dpr_eirr']:.1f}%","#198754" if p50>=12 else "#842029"),unsafe_allow_html=True)
k5.markdown(kcard("Safety Margin",f"{p50-12:+.1f}pp","P50 minus 12%","#198754" if p50>=12 else "#842029"),unsafe_allow_html=True)

st.divider()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# TABS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
tab_ov, tab_irr, tab_drv, tab_sw, tab_scn, tab_exp = st.tabs([
    "🏠 Overview",
    "📊 IRR Distributions",
    "🎯 Fragility Drivers",
    "🔑 Switching Values & OAT",
    "🔬 SCN & Stage 2",
    "📥 Export",
])

# ── TAB: OVERVIEW ─────────────────────────────────────────────────────────────
with tab_ov:
    st.markdown(f"""<div class='{"infob" if fi<50 else "warnb"}'>
    <b>Audit Result for {p['name']} under {sim_mode} mode:</b><br>
    Fragility Index = <b>{fi:.1f}%</b> | Verdict: <b>{_v(fi)}</b><br>
    P50 simulated EIRR = <b>{p50:.1f}%</b> | DPR stated = <b>{p['dpr_eirr']:.1f}%</b> |
    Safety margin = <b>{p50-12:+.1f}pp</b> above 12% hurdle<br>
    Primary fragility driver: <b>{tornado[0][0] if tornado else '—'}</b> (Spearman ρ = {tornado[0][1]:.3f})
    </div>""",unsafe_allow_html=True)

    # Mode comparison (always visible)
    st.markdown('<div class="sechdr">Procurement Mode Comparison</div>',unsafe_allow_html=True)
    with st.spinner("Computing all modes…"):
        all_fi=run_all_modes(p_json,min(n_iter,3000))
    best_m=min(all_fi,key=all_fi.get)

    fig_modes=go.Figure(go.Bar(x=list(all_fi.keys()),y=list(all_fi.values()),
                                marker_color=[_c(f) for f in all_fi.values()],opacity=.87,
                                text=[f"{f:.0f}%" for f in all_fi.values()],textposition="outside",
                                hovertemplate="%{x}: FI=%{y:.1f}%<extra></extra>"))
    fig_modes.add_hline(y=50,line_dash="dash",line_color="#DC3545",opacity=.5,
                         annotation_text="RED 50%",annotation_position="right")
    fig_modes.add_hline(y=25,line_dash="dash",line_color="#FFC107",opacity=.5,
                         annotation_text="AMBER 25%",annotation_position="right")
    fig_modes.update_layout(title="<b>FI% by Procurement Mode</b> — Same project, different risk structures",
                              height=320,plot_bgcolor="#FAFAFA",paper_bgcolor="white",
                              yaxis=dict(range=[0,110],title="FI%",gridcolor="#EEEEEE"),
                              margin=dict(l=45,r=80,t=55,b=40),showlegend=False)
    st.plotly_chart(fig_modes,use_container_width=True)

    delta_fi=all_fi[max(all_fi,key=all_fi.get)]-all_fi[best_m]
    if delta_fi>20:
        rectext=f"DPR's chosen mode ({p['dpr_mode']}) is optimal." if best_m==p["dpr_mode"] else \
                f"⚠️ Procurement mismatch: switch from {p['dpr_mode']} to **{best_m}** to reduce FI by {all_fi[p['dpr_mode']]-all_fi[best_m]:.0f}pp."
        st.markdown(f"<div class='{'infob' if best_m==p['dpr_mode'] else 'warnb'}'>{rectext}</div>",
                    unsafe_allow_html=True)

    if show_zs:
        st.divider()
        st.markdown('<div class="sechdr">🟢 Zero-Stress Calibration Proof</div>',unsafe_allow_html=True)
        zs_delta=abs(zs_eirr-p["dpr_eirr"]); status="✅ PASS" if zs_delta<.05 else f"⚠️ Δ={zs_delta:.3f}pp"
        st.markdown(f"""<div class='infob'>
        <b>Zero-Stress Test:</b> At exactly DPR input values (no overrun, no delay, traffic = DPR Year-1):
        Model output = <b>{zs_eirr:.2f}%</b> | DPR stated = <b>{p['dpr_eirr']:.2f}%</b> | {status}<br>
        <small>This proves the model is a stress-tester, not a rejection machine.
        The wide distribution in the IRR histograms is what happens under realistic uncertainty.</small>
        </div>""",unsafe_allow_html=True)
        zc1,zc2=st.columns(2)
        with zc1:
            fzs=go.Figure(go.Histogram(x=zs_arr,nbinsx=25,marker_color="#198754",opacity=.8))
            fzs.add_vline(x=p["dpr_eirr"],line_color="#212529",line_width=2,
                           annotation_text=f"DPR {p['dpr_eirr']:.1f}%")
            fzs.add_vline(x=12,line_dash="dash",line_color="#DC3545",line_width=2)
            fzs.update_layout(title="<b>Zero-Stress:</b> Spike at DPR EIRR",height=280,
                               plot_bgcolor="#FAFAFA",paper_bgcolor="white",showlegend=False,
                               xaxis_title="EIRR (%)",yaxis_title="Count",
                               margin=dict(l=45,r=20,t=55,b=40))
            st.plotly_chart(fzs,use_container_width=True)
        with zc2:
            fr=go.Figure(go.Histogram(x=ep,nbinsx=50,marker_color="#17A589",opacity=.8))
            fr.add_vline(x=p["dpr_eirr"],line_dash="dot",line_color="#212529",line_width=2,
                          annotation_text=f"DPR {p['dpr_eirr']:.1f}%")
            fr.add_vline(x=12,line_dash="dash",line_color="#DC3545",line_width=2)
            fr.update_layout(title=f"<b>Realistic:</b> FI = {fi:.1f}%",height=280,
                               plot_bgcolor="#FAFAFA",paper_bgcolor="white",showlegend=False,
                               xaxis_title="EIRR (%)",yaxis_title="Count",
                               margin=dict(l=45,r=20,t=55,b=40))
            st.plotly_chart(fr,use_container_width=True)

# ── TAB: IRR DISTRIBUTIONS ────────────────────────────────────────────────────
with tab_irr:
    st.markdown('<div class="sechdr">IRR Distributions — 10,000 Simulated Outcomes</div>',
                unsafe_allow_html=True)
    st.markdown("""<div class='infob'>
    <b>How to read:</b> Each bar = number of simulations producing that IRR.
    Bars <b>left of the red dashed line</b> (12% hurdle) = scenarios where project fails.
    FI = fraction of all bars to the left. DPR dotted line = consultant's claim.
    P20/P50/P80 = 20th/50th/80th percentile of the distribution.
    </div>""",unsafe_allow_html=True)

    c1,c2,c3=st.columns(3)
    with c1:
        st.plotly_chart(hist_fig(res["eirr_arr"],HURDLES["EIRR"],"#17A589","Economic IRR (EIRR)",
                                  p["dpr_eirr"],"Society's view | IRC SP:30 hurdle: 12%"),
                         use_container_width=True)
    with c2:
        fa=res["firr_arr"] if not np.all(np.isnan(res["firr_arr"])) else None
        st.plotly_chart(hist_fig(fa,HURDLES["FIRR"],"#8E44AD","Financial IRR (FIRR)",
                                  p.get("dpr_firr"),"Lender's view | WACC hurdle: 10%"),
                         use_container_width=True)
    with c3:
        qa=res["eq_arr"] if not np.all(np.isnan(res["eq_arr"])) else None
        eh=res.get("hurdle_eq") or HURDLES["EQ_BOT"]
        st.plotly_chart(hist_fig(qa,eh,"#2471A3","Equity IRR",
                                  p.get("dpr_eq"),f"Concessionaire's view | Hurdle: {eh*100:.0f}%"),
                         use_container_width=True)
    if sim_mode=="EPC" and not p.get("dpr_firr"):
        st.markdown("""<div class='infob'>ℹ️ <b>EPC mode:</b> FIRR and Equity IRR are not applicable
        — EPC has no private concession. To test hypothetically as HAM/BOT: check 'Has FIRR'
        in the sidebar and change the simulation mode.</div>""",unsafe_allow_html=True)

# ── TAB: FRAGILITY DRIVERS ────────────────────────────────────────────────────
with tab_drv:
    st.markdown('<div class="sechdr">Spearman Rank Correlation Tornado</div>',unsafe_allow_html=True)
    st.markdown("""<div class='infob'>
    Spearman ρ measures how strongly each variable's rank correlates with EIRR rank across
    all iterations. ρ = -0.9 for cost means: in iterations where cost is high, EIRR is almost
    always low. This captures both the variable's distribution width AND its sensitivity
    coefficient simultaneously — unlike OAT which varies one at a time.
    </div>""",unsafe_allow_html=True)

    names=[t[0] for t in tornado[:7]][::-1]; rhos=[t[1] for t in tornado[:7]][::-1]
    fig_tor=go.Figure(go.Bar(x=rhos,y=names,orientation="h",
                              marker_color=["#DC3545" if r<0 else "#198754" for r in rhos],opacity=.85,
                              text=[f"{r:+.3f}" for r in rhos],textposition="outside",
                              hovertemplate="%{y}<br>ρ = %{x:.4f}<extra></extra>"))
    fig_tor.add_vline(x=0,line_color="#212529",line_width=1)
    primary=tornado[0][0] if tornado else "—"
    fig_tor.update_layout(title=f"<b>Primary driver: {primary}</b>",
                           height=380,plot_bgcolor="#FAFAFA",paper_bgcolor="white",
                           xaxis=dict(title="Spearman ρ with EIRR",gridcolor="#EEEEEE",range=[-1.1,1.1]),
                           margin=dict(l=10,r=90,t=55,b=40),showlegend=False)
    st.plotly_chart(fig_tor,use_container_width=True)

    # Interpretation
    if "Cost" in primary:
        interp=f"Cost drives fragility because the EIRR buffer ({sw['buf']:.2f}pp) is thin relative to the realistic cost overrun range for this project class. The cost switching value is only +{sw['c_sw']:.1f}% — far below the CAG average of 71%."
    elif "Traffic" in primary:
        interp=f"Traffic drives fragility despite the EIRR buffer ({sw['buf']:.2f}pp) because the traffic sensitivity ({p.get('traf_sens','?')} pp/1%) amplifies small volume shortfalls. The DPR's jump-dependency ratio ({scn['jdr']:.2f}) indicates speculative traffic assumptions."
    elif "Delay" in primary:
        interp=f"Delay drives fragility — p_stall={scn['v07_ps']:.2f} means {scn['v07_ps']*100:.0f}% of iterations enter the catastrophic delay regime (36–90 months). This is driven by LA%={p['la_pct']}%."
    else:
        interp="Multiple variables contribute approximately equally to fragility."
    st.markdown(f"<div class='infob'><b>Interpretation:</b> {interp}</div>",unsafe_allow_html=True)

# ── TAB: SWITCHING VALUES & OAT ───────────────────────────────────────────────
with tab_sw:
    st.markdown('<div class="sechdr">Switching Values — Monitoring Thresholds (Objective 4 & 5)</div>',
                unsafe_allow_html=True)
    st.markdown("""<div class='infob'>
    A <b>switching value</b> (UK Green Book §6.103) is the minimum change in a variable
    required to push EIRR below the 12% hurdle — holding all others constant.
    These become <b>NHAI's monitoring thresholds</b>: if any variable approaches its switching
    value during construction or operation, mandatory PFFF revalidation is triggered.
    </div>""",unsafe_allow_html=True)

    sc1,sc2,sc3=st.columns(3)
    with sc1:
        c_color=_c(min(100,100-sw["c_sw"])) if sw["c_sw"]<100 else "#198754"
        st.markdown(f"""<div class='swcard' style='border-top-color:{c_color}'>
        <b>💰 Civil Cost (V05)</b><br><br>
        DPR estimate: <b>₹{p['civil_cr']:.0f} Cr</b><br>
        <b>Switching value: +{sw['c_sw']:.1f}% overrun</b><br>
        Project cost reaches: ₹{sw['c_sw_cr']:.0f} Cr<br><br>
        ⚠️ Alert threshold (80%): +{sw['c_alert']:.1f}%<br><br>
        <small>CAG N=94 average overrun: 71%<br>
        This project triggers at <b>{sw['c_sw']/71:.1f}× the average</b></small>
        </div>""",unsafe_allow_html=True)
    with sc2:
        t_miss=abs((sw["t_sw"]-1)*100)
        t_color=_c(min(100,100-t_miss*2)) if t_miss<50 else "#198754"
        st.markdown(f"""<div class='swcard' style='border-top-color:{t_color}'>
        <b>🚗 Traffic Volume (V01)</b><br><br>
        DPR Year-1 forecast: <b>{p['yr1_aadt']:,} PCU</b><br>
        <b>Switching value: {sw['t_sw']*100:.1f}% of DPR</b><br>
        Traffic falls to: {sw['t_sw_aadt']:,.0f} PCU<br><br>
        ⚠️ Alert threshold: {sw['t_alert_aadt']:,.0f} PCU<br><br>
        <small>Bain (2009) avg traffic miss: 40%<br>
        This project triggers at <b>{t_miss/40:.1f}× the average miss</b></small>
        </div>""",unsafe_allow_html=True)
    with sc3:
        d_color=_c(min(100,100-sw["d_sw"]/2)) if sw["d_sw"]<60 else "#198754"
        st.markdown(f"""<div class='swcard' style='border-top-color:{d_color}'>
        <b>⏱️ Construction Delay (V07)</b><br><br>
        DPR schedule: <b>{p.get('build_mo',36)} months</b><br>
        <b>Switching value: {sw['d_sw']:.0f} months delay</b><br>
        Total becomes: {p.get('build_mo',36)+sw['d_sw']:.0f} months<br><br>
        ⚠️ Alert threshold: {sw['d_alert']:.0f} months delay<br><br>
        <small>CAG average delay: 24 months<br>
        This project triggers at <b>{sw['d_sw']/24:.1f}× the average delay</b></small>
        </div>""",unsafe_allow_html=True)

    st.divider()
    st.markdown('<div class="sechdr">OAT Sensitivity — Individual Variable Effect on EIRR</div>',
                unsafe_allow_html=True)

    lvls=[-30,-20,-10,0,10,20,30]
    fig_oat=go.Figure()
    fig_oat.add_trace(go.Scatter(x=lvls,y=[oat_data[l][0] for l in lvls],
                                  mode="lines+markers",name="Cost change (V05)",
                                  line=dict(color="#DC3545",width=2.5),marker=dict(size=8),
                                  hovertemplate="Cost %{x:+d}%<br>EIRR: %{y:.2f}%<extra></extra>"))
    fig_oat.add_trace(go.Scatter(x=lvls,y=[oat_data[l][1] for l in lvls],
                                  mode="lines+markers",name="Traffic change (V01)",
                                  line=dict(color="#0D6EFD",width=2.5),marker=dict(size=8),
                                  hovertemplate="Traffic %{x:+d}%<br>EIRR: %{y:.2f}%<extra></extra>"))
    fig_oat.add_hline(y=12,line_dash="dash",line_color="#DC3545",line_width=2,
                       annotation_text="12% Hurdle",annotation_position="right")
    fig_oat.add_hline(y=p["dpr_eirr"],line_dash="dot",line_color="#212529",
                       annotation_text=f"DPR EIRR {p['dpr_eirr']:.1f}%",annotation_position="right")
    # Switching value markers
    sw_c_lvl=sw["c_sw"]; sw_t_lvl=-abs((sw["t_sw"]-1)*100)
    if abs(sw_c_lvl)<=30:
        fig_oat.add_vline(x=sw_c_lvl,line_dash="longdash",line_color="#DC3545",line_width=1.2,
                           annotation_text=f"Cost SW: +{sw_c_lvl:.0f}%",annotation_position="top")
    if abs(sw_t_lvl)<=30:
        fig_oat.add_vline(x=sw_t_lvl,line_dash="longdash",line_color="#0D6EFD",line_width=1.2,
                           annotation_text=f"Traffic SW: {sw_t_lvl:.0f}%",annotation_position="top left")
    fig_oat.update_layout(
        title="<b>OAT Sensitivity: EIRR response to ±30% change in each variable</b><br>"
              "<sup>Steeper slope = more sensitive. Vertical lines = switching value (EIRR crosses 12%)</sup>",
        height=450,plot_bgcolor="#FAFAFA",paper_bgcolor="white",
        xaxis=dict(title="Variable Change (%)",gridcolor="#EEEEEE",dtick=10,
                    zeroline=True,zerolinecolor="#ccc"),
        yaxis=dict(title="EIRR (%)",gridcolor="#EEEEEE"),
        legend=dict(orientation="h",y=-.12),margin=dict(l=50,r=120,t=70,b=80))
    st.plotly_chart(fig_oat,use_container_width=True)

    st.divider()
    st.markdown('<div class="sechdr">Project-Specific Monitoring Milestones (Obj 5)</div>',
                unsafe_allow_html=True)
    milestones=[
        ("M1","Land Acquisition",f"At construction award date",
         f"LA% ≥ {min(80,p['la_pct']+20):.0f}% required. Current: {p['la_pct']}% → p_stall={scn['v07_ps']:.2f}",
         f"If LA% < {min(80,p['la_pct']+20):.0f}% at award: delay regime activates. Rerun PFFF with actual LA%."),
        ("M2","Cost Trajectory",f"At 50% construction ({p.get('build_mo',36)//2:.0f} months)",
         f"Alert: >{sw['c_alert']:.1f}% overrun (₹{p['civil_cr']*(1+sw['c_alert']/100):.0f}Cr) | Trigger: >{sw['c_sw']:.1f}%",
         f"Extrapolate RA bills. If trajectory implies cost > ₹{sw['c_sw_cr']:.0f}Cr: mandatory revalidation."),
        ("M3","Year-1 Traffic",f"12 months after opening",
         f"Alert: <{sw['t_alert_aadt']:,.0f} PCU | Trigger: <{sw['t_sw_aadt']:,.0f} PCU (DPR={p['yr1_aadt']:,})",
         f"Independent traffic count. If actual < {sw['t_sw_aadt']:,.0f}: rerun PFFF with actual AADT as anchor."),
        ("M4","Year-3 Full Revalidation",f"36 months after opening",
         "Full CBA revalidation with actual cost, actual traffic, revised growth",
         "Update all DPR assumptions with 3-year actuals. Rerun PFFF. If FI improved: record positive deviation."),
    ]
    for code_m,title,timing,thresh,action in milestones:
        with st.expander(f"**{code_m}: {title}** — {timing}"):
            mc1,mc2=st.columns([2,3])
            mc1.markdown(f"**Threshold:** {thresh}")
            mc2.markdown(f"**Action:** {action}")

# ── TAB: SCN & STAGE 2 ────────────────────────────────────────────────────────
with tab_scn:
    c_scn,c_rcf=st.columns(2)
    with c_scn:
        st.markdown('<div class="sechdr">SCN Conditioning Parameters</div>',unsafe_allow_html=True)
        st.markdown("""<div class='infob'>These observable DPR-stage characteristics shift the
        probability distributions before MCS runs. They are read from the DPR and portals —
        not assumed by the model.</div>""",unsafe_allow_html=True)
        rows=[("Survey Age (DPR yr)",f"{scn['survey_age']} yr",f"DPR {p.get('dpr_yr')} − Survey {p.get('survey_yr')}"),
              ("Traffic σ Mult",f"×{scn['traf_sig_mult']:.2f}","Staleness → wider uncertainty (not lower mean)"),
              ("Cost SCN Score",f"{scn['cost_scn']:.3f}","0=best class, 1=worst. Drives V05 shape."),
              ("V05 Mean Overrun",f"×{scn['v05_mean_mult']:.3f}","Expected civil cost based on geotech/contractor/terrain"),
              ("V05 σ_log",f"{scn['v05_sigma']:.3f}","Capped at 0.20 for COMPLETE geotech"),
              ("p_stall",f"{scn['v07_ps']:.2f}",f"P(catastrophic delay). Based on LA={p['la_pct']}%+forest+community"),
              ("V06 LA Mult",f"×{scn['v06_mean_mult']:.2f}","LARR 2013 statutory floor → structural underestimation"),
              ("JDR",f"{scn['jdr']:.2f}","yr1/base AADT. High = speculative traffic assumption"),
              ("Beat Weight w2",f"{scn['w2']:.0%}","P(induced demand exceeds DPR forecast)")]
        st.dataframe(pd.DataFrame(rows,columns=["Parameter","Value","Meaning"]),
                     hide_index=True,use_container_width=True,height=360)
    with c_rcf:
        st.markdown('<div class="sechdr">Stage 2 — RCF Acid Test</div>',unsafe_allow_html=True)
        st.markdown("""<div class='infob'>Stage 2 applies P80 cost + P20 traffic + P80 delay
        simultaneously and recomputes EIRR. Triggered only for Amber/Red projects.</div>""",
                    unsafe_allow_html=True)
        if rcf is None:
            st.markdown(f"""<div style='background:#D1E7DD;border-left:5px solid #198754;
            border-radius:8px;padding:16px'>
            <b style='color:#198754'>✅ GREEN — Stage 2 Not Required</b><br><br>
            FI={fi:.1f}% &lt; 25%. Project robust under all stress scenarios.<br><br>
            P50 EIRR: <b>{p50:.2f}%</b> | P20 EIRR: <b>{p20:.2f}%</b>
            </div>""",unsafe_allow_html=True)
        else:
            gap=12-rcf["rcf_eirr"]; rc="#198754" if rcf["rcf_eirr"]>=12 else "#842029"
            rb="#D1E7DD" if rcf["rcf_eirr"]>=12 else "#F8D7DA"
            st.markdown(f"""<div style='background:{rb};border-left:5px solid {rc};border-radius:8px;padding:16px'>
            <b style='color:{rc}'>{rcf['decision']}</b><br><br>
            P80 Cost: ×{rcf['cost_uplift']:.2f} | P20 Traffic: ×{rcf['traf_haircut']:.2f} | P80 Delay: {rcf['p80_delay']:.0f}mo<br><br>
            RCF EIRR: <b>{rcf['rcf_eirr']:.2f}%</b> (gap = {gap:+.2f}pp)<br><br>
            <b>{rcf['response']}</b>
            </div>""",unsafe_allow_html=True)

# ── TAB: EXPORT ───────────────────────────────────────────────────────────────
with tab_exp:
    st.markdown('<div class="sechdr">Export Audit Data</div>',unsafe_allow_html=True)

    def build_xl():
        from openpyxl import Workbook as WB
        from openpyxl.styles import PatternFill as PF, Font as FN, Alignment as AL
        from openpyxl.utils import get_column_letter as gcl
        wb=WB(); ws1=wb.active; ws1.title="Iterations"
        hdr=["Iter","EIRR_%","FIRR_%","Equity_%","CivilCost_Cr","LA_Cr","Delay_Mo","Traffic_AADT","Growth_%","VOC","VoT","Stall"]
        for j,h in enumerate(hdr,1):
            c=ws1.cell(1,j); c.value=h; c.font=FN(bold=True,color="FFFFFF")
            c.fill=PF("solid",fgColor="1F497D"); c.alignment=AL(horizontal="center")
        n=len(samp["v05"]); fp=res["firr_arr"]*100; ep_=res["eq_arr"]*100
        for i in range(n):
            ws1.append([i+1,round(res["eirr_arr"][i]*100,4),
                        round(float(fp[i]),4) if not np.isnan(fp[i]) else "N/A",
                        round(float(ep_[i]),4) if not np.isnan(ep_[i]) else "N/A",
                        round(samp["v05"][i],2),round(samp["v06"][i],2),
                        round(samp["v07"][i],2),int(samp["v01"][i]),
                        round(samp["v02"][i]*100,4),round(samp["v10"][i],4),
                        round(samp["v11"][i],4),int(samp["reg"][i])])
        for j in range(1,13): ws1.column_dimensions[gcl(j)].width=14

        ws2=wb.create_sheet("Summary")
        sumrows=[("Project",p["name"]),("Mode",sim_mode),("Iterations",n_iter),
                 ("DPR EIRR",p["dpr_eirr"]),("Zero-Stress EIRR",round(zs_eirr,3)),
                 ("FI_EIRR",round(res["fi_eirr"],2)),("FI_FIRR",round(res["fi_firr"],2) if not np.isnan(res["fi_firr"]) else "N/A"),
                 ("FI_Eq",round(res["fi_eq"],2) if not np.isnan(res["fi_eq"]) else "N/A"),
                 ("FI_Primary",round(fi,2)),("Verdict",_v(fi)),
                 ("P20",round(p20,2)),("P50",round(p50,2)),("P80",round(p80,2)),
                 ("Safety Margin",round(p50-12,2)),
                 ("==Switching Values==",""),
                 ("Cost SW %",round(sw["c_sw"],1)),("Cost SW Cr",round(sw["c_sw_cr"],0)),
                 ("Traffic SW %",round(sw["t_sw"]*100,1)),("Traffic SW AADT",round(sw["t_sw_aadt"],0)),
                 ("Delay SW mo",round(sw["d_sw"],0)),
                 ("==SCN==",""),("cost_scn",round(scn["cost_scn"],3)),
                 ("p_stall",round(scn["v07_ps"],3)),("JDR",round(scn["jdr"],3)),
                 ("Primary Driver",tornado[0][0] if tornado else "—")]
        for i,(k,v) in enumerate(sumrows,1):
            ws2.cell(i,1).value=k; ws2.cell(i,1).font=FN(bold=True); ws2.cell(i,2).value=v
        ws2.column_dimensions["A"].width=24; ws2.column_dimensions["B"].width=28

        ws3=wb.create_sheet("OAT Sensitivity")
        ws3.append(["Change_%","EIRR_CostOAT_%","EIRR_TrafficOAT_%"])
        for l in lvls: ws3.append([l,round(oat_data[l][0],3),round(oat_data[l][1],3)])

        ws4=wb.create_sheet("Fragility Drivers")
        ws4.append(["Rank","Variable","Spearman_rho","Direction"])
        for i,(name,rho) in enumerate(tornado,1):
            ws4.append([i,name,round(rho,4),"Higher→lower EIRR" if rho<0 else "Higher→higher EIRR"])
        return wb

    if st.button("📊 Build Full Audit Report (Excel)",type="primary",use_container_width=True):
        with st.spinner("Building…"):
            wb=build_xl(); buf=io.BytesIO(); wb.save(buf)
        st.download_button("⬇️ Download Excel",buf.getvalue(),
                           f"PFFF_{p['name'][:25].replace(' ','_')}.xlsx",
                           "application/vnd.ms-excel",use_container_width=True)

    df_csv=pd.DataFrame({"EIRR_%":res["eirr_arr"]*100,"FIRR_%":res["firr_arr"]*100,
                          "Equity_%":res["eq_arr"]*100,"CivilCost_Cr":samp["v05"],
                          "Delay_Mo":samp["v07"],"Traffic_AADT":samp["v01"]})
    st.download_button("⬇️ Download CSV",df_csv.to_csv(index=False),
                        f"PFFF_{p['name'][:20].replace(' ','_')}.csv","text/csv",use_container_width=True)

st.divider()
st.caption("PFFF v12 | SPA Delhi M.BEM 2024 | Varshni M S | "
           "Sources: IRC SP:30:2019, CAG 19/2023, CAG 24/2014, LARR 2013, "
           "Flyvbjerg (2003), Bain (2009), UK Green Book 2022")
