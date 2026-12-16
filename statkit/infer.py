"""抽樣與統計推論（Ch8 抽樣、Ch9 抽樣分布、Ch10 估計、Ch11 假設檢定、Ch12 單一母體推論、HW08–HW13）。

用法：
    sk.ci_mean(xbar=370.16, sigma=75, n=25)                       # σ 已知 → z 區間
    sk.ci_mean(df['Rent'])                                        # σ 未知 → t 區間（df = n − 1）
    sk.test_mean(xbar=52, s=15, n=25, mu0=50, alpha=0.1)          # 雙尾 t 檢定
    sk.test_mean(xbar=178, sigma=65, n=400, mu0=170, tail='right')
    sk.test_var(s2=220, n=100, sigma2_0=300)                      # 卡方檢定
    sk.ci_prop(97, 344)、sk.test_prop(58, 400, p0=0.12, tail='right', alpha=0.1)
    sk.type2(mu0=170, mu1=180, sigma=65, n=400)                   # β 與檢定力
    sk.oc_curve(mu0=400, sigma=50, n=[10, 50, 100])               # OC 曲線

每個函式都會印出：假設、算式、臨界值、p 值、結論，以及「課程寫法」的程式碼（只用 scipy），
把程式碼貼進答案，匯出的 HTML 不需要 statkit 也看得懂。
tail：'two'（雙尾 ≠）、'right'（右尾 >）、'left'（左尾 <）；也可以寫 '!='、'>'、'<'。
"""
import math

import numpy as np
import pandas as pd
from scipy import stats

from ._style import ACCENT, HIGHLIGHT, fmt, new_ax

_TAILS = {
    "two": "two", "two-sided": "two", "both": "two", "!=": "two", "≠": "two", "<>": "two", "雙尾": "two",
    "right": "right", "greater": "right", ">": "right", "右尾": "right",
    "left": "left", "less": "left", "<": "left", "左尾": "left",
}
_TAIL_NAME = {"two": "雙尾", "right": "右尾", "left": "左尾"}


class Result(dict):
    """推論的結果：可以用 r['p'] 或 r.p 取值；在 notebook 裡只顯示一行摘要（詳細內容已經印在上面）。"""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k) from None

    def __repr__(self):
        return self.get("_summary") or super().__repr__()


def _tail(tail):
    t = _TAILS.get(str(tail).strip().lower())
    if not t:
        raise ValueError(f"tail 要是 'two'、'right'、'left'（或 '!='、'>'、'<'），不是 {tail!r}")
    return t


def _hyp(sym, v0, tail):
    v = fmt(v0)
    return {"two": (f"H₀：{sym} = {v}", f"H₁：{sym} ≠ {v}"),
            "right": (f"H₀：{sym} ≤ {v}", f"H₁：{sym} > {v}"),
            "left": (f"H₀：{sym} ≥ {v}", f"H₁：{sym} < {v}")}[tail]


def _r(v, d=4):
    return f"{v:.{d}f}"


def _alpha_from_conf(conf):
    if not 0 < conf < 1:
        raise ValueError(f"信心水準 conf 要在 0 和 1 之間（例如 0.95），不是 {conf}")
    return 1 - conf


def _data_summary(data, name):
    """原始資料 → (x̄, s, n, 程式碼開頭)。"""
    arr = pd.Series(data).dropna().astype(float).to_numpy()
    if arr.size < 2:
        raise ValueError("資料至少要 2 筆")
    head = f"x_bar = np.mean({name})\ns = np.std({name}, ddof=1)\nn = len({name})"
    return float(arr.mean()), float(arr.std(ddof=1)), int(arr.size), head


def _fpc(n, N):
    """有限母體修正因子：n/N > 0.05 才乘（課程的規則）。回傳 (因子, 說明, 程式碼的乘數)。"""
    if not N:
        return 1.0, None, ""
    f = n / N
    if f <= 0.05:
        return 1.0, f"n/N = {fmt(n)}/{fmt(N)} = {f:.4f} ≤ 0.05，不用有限母體修正", ""
    k = math.sqrt((N - n) / (N - 1))
    return k, (f"n/N = {fmt(n)}/{fmt(N)} = {f:.4f} > 0.05 → 標準誤乘有限母體修正 "
               f"√((N − n)/(N − 1)) = {k:.4f}"), f" * (({fmt(N)} - {fmt(n)}) / ({fmt(N)} - 1)) ** 0.5"


def _print_code(code):
    print("程式碼：\n" + code)


def _conclusion(reject, h1, p, alpha):
    sign = "≤" if reject else ">"
    claim = h1.split("：", 1)[1]
    if reject:
        return f"p 值 = {p:.4f} {sign} α = {fmt(alpha)} → 拒絕 H₀，有足夠證據支持 {claim}"
    return f"p 值 = {p:.4f} {sign} α = {fmt(alpha)} → 不拒絕 H₀，沒有足夠證據支持 {claim}（不能說「接受 H₀」）"


# ---------------------------------------------------------------- 平均數

def _mean_inputs(data, xbar, s, sigma, n, name):
    if data is not None:
        xbar_v, s_v, n_v, head = _data_summary(data, name)
        if sigma is not None:                       # σ 已知時用不到 s
            head = "\n".join(line for line in head.splitlines() if not line.startswith("s = "))
        return xbar_v, s_v, n_v, head, "x_bar", "s", "n"
    if xbar is None or n is None or (s is None and sigma is None):
        raise ValueError("請給原始資料，或給 xbar、n，以及 sigma（σ 已知）或 s（σ 未知）")
    return float(xbar), (None if s is None else float(s)), int(n), "", fmt(xbar), (None if s is None else fmt(s)), fmt(n)


def _mean_interval(data, xbar, s, sigma, n, conf, N, name):
    a = _alpha_from_conf(conf)
    xbar, s, n, head, xc, sc, nc = _mean_inputs(data, xbar, s, sigma, n, name)
    k, fpc_note, fpc_code = _fpc(n, N)
    lines = []
    if sigma is not None:
        crit = float(stats.norm.isf(a / 2))
        sd, sdc, dist = float(sigma), fmt(sigma), "z"
        lines.append("σ 已知 → z 區間：x̄ ± z_{α/2} · σ/√n")
        crit_code = f"crit = stats.norm.isf({fmt(a)} / 2)"
        crit_txt = f"z_{{α/2}} = z_{fmt(a / 2)} = {crit:.4f}"
    else:
        crit = float(stats.t.isf(a / 2, df=n - 1))
        sd, sdc, dist = s, sc, "t"
        lines.append(f"σ 未知 → t 區間：x̄ ± t_{{α/2}} · s/√n，自由度 ν = n − 1 = {n - 1}")
        crit_code = f"crit = stats.t.isf({fmt(a)} / 2, df={nc} - 1)"
        crit_txt = f"t_{{α/2, {n - 1}}} = {crit:.4f}"
    se = sd / math.sqrt(n) * k
    half = crit * se
    lines.append(f"x̄ = {_r(xbar)}，{'σ' if dist == 'z' else 's'} = {_r(sd)}，n = {n}，"
                 f"信心水準 {fmt(conf * 100)}%（α = {fmt(a)}）")
    if fpc_note:
        lines.append(fpc_note)
    lines.append(crit_txt)
    lines.append(f"誤差界限 = {crit:.4f} × {_r(sd)}/√{n}{f' × {k:.4f}' if k != 1 else ''} = {half:.4f}")
    code = (head + "\n" if head else "") + crit_code + "\n" + \
        f"half = crit * {sdc} / {nc} ** 0.5{fpc_code}"
    return dict(xbar=xbar, sd=sd, n=n, crit=crit, se=se, half=half, lower=xbar - half, upper=xbar + half,
                dist=dist, alpha=a, lines=lines, code=code, xc=xc)


def ci_mean(data=None, *, xbar=None, s=None, sigma=None, n=None, conf=0.95, N=None, name="x", digits=4):
    """平均數 μ 的信賴區間（Ch10 σ 已知用 z；Ch12 σ 未知用 t，自由度 n − 1）。

    參數
        data     : 原始資料（list、Series）；給了就自動算 x̄、s、n
        xbar, n  : 沒有原始資料時，給樣本平均數與樣本數
        sigma    : 母體標準差 σ（題目說 σ 已知 / assume the standard deviation is ...）→ z
        s        : 樣本標準差 s（σ 未知）→ t
        conf     : 信心水準，例如 0.95
        N        : 母體大小；n/N > 0.05 時自動乘有限母體修正
        name     : 印出的程式碼裡，原始資料的變數名稱（例如 "df['Rent']"）
    回傳
        Result：lower、upper、half（誤差界限）、crit（臨界值）、se（標準誤）
    例
        sk.ci_mean(xbar=370.16, sigma=75, n=25)                  # Doll 電腦 [340.76, 399.56]
        sk.ci_mean(xbar=550, s=60, n=10)                          # 公寓租金 t 區間
        sk.ci_mean(df['Rounds'], sigma=12, name="df['Rounds']")  # HW10 10.27
    """
    r = _mean_interval(data, xbar, s, sigma, n, conf, N, name)
    for line in r["lines"]:
        print(line)
    print(f"{fmt(conf * 100)}% 信賴區間：{_r(r['xbar'], digits)} ± {_r(r['half'], digits)} = "
          f"[{_r(r['lower'], digits)}, {_r(r['upper'], digits)}]")
    print("解讀：重複抽樣很多次、每次都這樣做區間，約有 "
          f"{fmt(conf * 100)}% 的區間會涵蓋 μ（不是「μ 有 {fmt(conf * 100)}% 的機率在這個區間裡」）")
    _print_code(r["code"] + f"\nprint({r['xc']} - half, {r['xc']} + half)")
    return Result(lower=r["lower"], upper=r["upper"], half=r["half"], crit=r["crit"], se=r["se"], xbar=r["xbar"],
                  _summary=f"[{_r(r['lower'], digits)}, {_r(r['upper'], digits)}]")


def ci_total(data=None, *, N, xbar=None, s=None, sigma=None, n=None, conf=0.95, name="x", digits=4):
    """母體總和 Nμ 的信賴區間（Ch12 §5）：把平均數的區間乘上 N；n/N > 0.05 時標準誤乘有限母體修正。

    例
        sk.ci_total(xbar=..., s=..., n=125, N=8659)
    """
    r = _mean_interval(data, xbar, s, sigma, n, conf, N, name)
    print(f"母體總和 = N × μ，N = {fmt(N)}：先求 μ 的區間，再乘 N")
    for line in r["lines"]:
        print(line)
    lo, hi = N * r["lower"], N * r["upper"]
    print(f"μ 的 {fmt(conf * 100)}% 信賴區間：[{_r(r['lower'], digits)}, {_r(r['upper'], digits)}]")
    print(f"總和的 {fmt(conf * 100)}% 信賴區間：N × [LCL, UCL] = [{lo:,.{digits}f}, {hi:,.{digits}f}]")
    _print_code(r["code"] + f"\nprint({fmt(N)} * ({r['xc']} - half), {fmt(N)} * ({r['xc']} + half))")
    return Result(lower=lo, upper=hi, mean_lower=r["lower"], mean_upper=r["upper"],
                  _summary=f"[{lo:,.{digits}f}, {hi:,.{digits}f}]")


def test_mean(data=None, *, mu0, xbar=None, s=None, sigma=None, n=None, alpha=0.05, tail="two", name="x"):
    """平均數 μ 的假設檢定（Ch11 σ 已知用 z；Ch12 σ 未知用 t）。三種方法（拒絕域、檢定統計量、p 值）一起印。

    參數
        data      : 原始資料；或給 xbar、n 與 sigma / s
        mu0       : H₀ 的假設值 μ₀
        alpha     : 顯著水準
        tail      : 'two'（H₁：μ ≠ μ₀）、'right'（H₁：μ > μ₀）、'left'（H₁：μ < μ₀）
                    → 研究想證明的放 H₁，等號放 H₀
    回傳
        Result：stat（z 或 t）、p、crit（臨界值，雙尾是正的那一個）、reject（是否拒絕 H₀）、
                xbar_crit（以 x̄ 表示的臨界值）
    例
        sk.test_mean(xbar=178, sigma=65, n=400, mu0=170, tail='right')        # Ch11 帳單：z = 2.46，p = .0069
        sk.test_mean(xbar=52, s=15, n=25, mu0=50, alpha=0.1)                  # HW12 12.12：p = .5113
        sk.test_mean(df['Weight'], mu0=1000, tail='left', name="df['Weight']")
    """
    t = _tail(tail)
    xbar_v, s_v, n_v, head, xc, sc, nc = _mean_inputs(data, xbar, s, sigma, n, name)
    h0, h1 = _hyp("μ", mu0, t)
    if sigma is not None:
        dist, sd, sdc, sym = stats.norm(), float(sigma), fmt(sigma), "z"
        df_kw, df_txt = "", ""
        print(f"{h0}　{h1}（{_TAIL_NAME[t]}）　σ 已知 → z 檢定")
    else:
        dist, sd, sdc, sym = stats.t(n_v - 1), s_v, sc, "t"
        df_kw, df_txt = f", df={nc} - 1", f", {n_v - 1}"
        print(f"{h0}　{h1}（{_TAIL_NAME[t]}）　σ 未知 → t 檢定，自由度 ν = n − 1 = {n_v - 1}")
    se = sd / math.sqrt(n_v)
    stat = (xbar_v - mu0) / se
    sname = "σ" if sym == "z" else "s"
    print(f"{sym} = (x̄ − μ₀) / ({sname}/√n) = ({_r(xbar_v)} − {fmt(mu0)}) / ({_r(sd)}/√{n_v}) = {stat:.4f}")
    fn = "norm" if sym == "z" else "t"
    if t == "two":
        crit = float(dist.isf(alpha / 2))
        p = float(2 * dist.sf(abs(stat)))
        reject = p <= alpha
        lo, hi = mu0 - crit * se, mu0 + crit * se
        print(f"臨界值 ±{sym}_{{α/2{df_txt}}} = ±{crit:.4f}；拒絕域 |{sym}| ≥ {crit:.4f}，"
              f"以 x̄ 表示：x̄ ≤ {lo:.4f} 或 x̄ ≥ {hi:.4f}")
        print(f"p 值 = 2 × Pr({sym.upper()} ≥ |{stat:.4f}|) = {p:.4f}")
        crit_code = f"crit = stats.{fn}.isf({fmt(alpha)} / 2{df_kw})"
        p_code = f"p = 2 * stats.{fn}.sf(abs({sym}){df_kw})"
        xcrit = (lo, hi)
    elif t == "right":
        crit = float(dist.isf(alpha))
        p = float(dist.sf(stat))
        reject = p <= alpha
        xcrit = mu0 + crit * se
        print(f"臨界值 {sym}_{{α{df_txt}}} = {crit:.4f}；拒絕域 {sym} ≥ {crit:.4f}，以 x̄ 表示：x̄ ≥ {xcrit:.4f}")
        print(f"p 值 = Pr({sym.upper()} ≥ {stat:.4f}) = {p:.4f}")
        crit_code = f"crit = stats.{fn}.isf({fmt(alpha)}{df_kw})"
        p_code = f"p = stats.{fn}.sf({sym}{df_kw})"
    else:
        crit = float(dist.isf(alpha))
        p = float(dist.cdf(stat))
        reject = p <= alpha
        xcrit = mu0 - crit * se
        print(f"臨界值 −{sym}_{{α{df_txt}}} = {-crit:.4f}；拒絕域 {sym} ≤ {-crit:.4f}，以 x̄ 表示：x̄ ≤ {xcrit:.4f}")
        print(f"p 值 = Pr({sym.upper()} ≤ {stat:.4f}) = {p:.4f}")
        crit_code = f"crit = -stats.{fn}.isf({fmt(alpha)}{df_kw})"
        p_code = f"p = stats.{fn}.cdf({sym}{df_kw})"
    print("結論：" + _conclusion(reject, h1, p, alpha))
    code = (head + "\n" if head else "") + f"{sym} = ({xc} - {fmt(mu0)}) / ({sdc} / {nc} ** 0.5)\n" + \
        f"{crit_code}\n{p_code}\nprint({sym}, crit, p)"
    _print_code(code)
    return Result(stat=stat, p=p, crit=crit, reject=reject, xbar_crit=xcrit, se=se,
                  _summary=f"{sym} = {stat:.4f}，p = {p:.4f}，{'拒絕 H₀' if reject else '不拒絕 H₀'}")


# ---------------------------------------------------------------- 變異數（卡方）

def _var_inputs(data, s2, s, n, name):
    if data is not None:
        arr = pd.Series(data).dropna().astype(float).to_numpy()
        return float(arr.var(ddof=1)), int(arr.size), f"s2 = np.var({name}, ddof=1)\nn = len({name})\n", "s2", "n"
    if n is None or (s2 is None and s is None):
        raise ValueError("請給原始資料，或給 s2（樣本變異數）或 s（樣本標準差），以及 n")
    v = float(s2) if s2 is not None else float(s) ** 2
    return v, int(n), "", (fmt(s2) if s2 is not None else f"{fmt(s)} ** 2"), fmt(n)


def ci_var(data=None, *, s2=None, s=None, n=None, conf=0.95, name="x", digits=4):
    """變異數 σ² 的信賴區間（Ch12，母體要是常態）：[(n−1)s²/χ²_{α/2}, (n−1)s²/χ²_{1−α/2}]。

    區間不對稱（卡方右偏）；下限除以「大的」卡方值，上限除以「小的」卡方值。
    例
        sk.ci_var(s2=0.6333, n=25, conf=0.99)       # 裝填機 [0.3336, 1.5375]
    """
    a = _alpha_from_conf(conf)
    v, n, head, vc, nc = _var_inputs(data, s2, s, n, name)
    big, small = float(stats.chi2.isf(a / 2, n - 1)), float(stats.chi2.ppf(a / 2, n - 1))
    lo, hi = (n - 1) * v / big, (n - 1) * v / small
    print(f"變異數的區間用卡方分布，自由度 ν = n − 1 = {n - 1}（母體要近似常態）")
    print(f"s² = {_r(v)}，n = {n}；χ²_{{α/2}} = {big:.4f}（右尾 {fmt(a / 2)}），"
          f"χ²_{{1−α/2}} = {small:.4f}（左尾 {fmt(a / 2)}）")
    print(f"LCL = (n−1)s²/χ²_{{α/2}} = {n - 1} × {_r(v)} / {big:.4f} = {lo:.{digits}f}")
    print(f"UCL = (n−1)s²/χ²_{{1−α/2}} = {n - 1} × {_r(v)} / {small:.4f} = {hi:.{digits}f}")
    print(f"σ² 的 {fmt(conf * 100)}% 信賴區間：[{lo:.{digits}f}, {hi:.{digits}f}]　"
          f"（σ 的區間：開根號 [{math.sqrt(lo):.{digits}f}, {math.sqrt(hi):.{digits}f}]）")
    _print_code(f"{head}chi2_upper = stats.chi2.ppf(1 - {fmt(a)} / 2, df={nc} - 1)\n"
                f"chi2_lower = stats.chi2.ppf({fmt(a)} / 2, df={nc} - 1)\n"
                f"print(({nc} - 1) * {vc} / chi2_upper, ({nc} - 1) * {vc} / chi2_lower)")
    return Result(lower=lo, upper=hi, _summary=f"[{lo:.{digits}f}, {hi:.{digits}f}]")


def test_var(data=None, *, sigma2_0, s2=None, s=None, n=None, alpha=0.05, tail="two", name="x"):
    """變異數 σ² 的卡方檢定（Ch12、HW12）：χ² = (n − 1)s² / σ₀²，自由度 n − 1。

    雙尾 p 值 = 2 × min(左尾, 右尾)；左尾臨界值要查 χ²_{1−α}，不能取負號。
    例
        sk.test_var(s2=220, n=100, sigma2_0=300)                   # HW12 12.70：p = .0427
        sk.test_var(s2=0.6333, n=25, sigma2_0=1, alpha=0.01, tail='left')   # 裝填機：χ² = 15.20，p = .0852
    """
    t = _tail(tail)
    v, n, head, vc, nc = _var_inputs(data, s2, s, n, name)
    h0, h1 = _hyp("σ²", sigma2_0, t)
    chi = (n - 1) * v / sigma2_0
    left, right = float(stats.chi2.cdf(chi, n - 1)), float(stats.chi2.sf(chi, n - 1))
    print(f"{h0}　{h1}（{_TAIL_NAME[t]}）　卡方檢定，自由度 ν = n − 1 = {n - 1}（母體要近似常態）")
    print(f"χ² = (n − 1)s² / σ₀² = {n - 1} × {_r(v)} / {fmt(sigma2_0)} = {chi:.4f}")
    if t == "two":
        lo, hi = float(stats.chi2.ppf(alpha / 2, n - 1)), float(stats.chi2.isf(alpha / 2, n - 1))
        p = 2 * min(left, right)
        crit = (lo, hi)
        print(f"臨界值 χ²_{{1−α/2}} = {lo:.4f}、χ²_{{α/2}} = {hi:.4f}；拒絕域 χ² ≤ {lo:.4f} 或 χ² ≥ {hi:.4f}")
        print(f"p 值 = 2 × min(左尾 {left:.4f}, 右尾 {right:.4f}) = {p:.4f}")
        crit_code = (f"crit = (stats.chi2.ppf({fmt(alpha)} / 2, df={nc} - 1), "
                     f"stats.chi2.ppf(1 - {fmt(alpha)} / 2, df={nc} - 1))")
        p_code = f"p = 2 * min(stats.chi2.cdf(chi2, df={nc} - 1), stats.chi2.sf(chi2, df={nc} - 1))"
    elif t == "right":
        crit = float(stats.chi2.isf(alpha, n - 1))
        p = right
        print(f"臨界值 χ²_{{α}} = {crit:.4f}；拒絕域 χ² ≥ {crit:.4f}")
        print(f"p 值 = Pr(χ² ≥ {chi:.4f}) = {p:.4f}")
        crit_code = f"crit = stats.chi2.ppf(1 - {fmt(alpha)}, df={nc} - 1)"
        p_code = f"p = stats.chi2.sf(chi2, df={nc} - 1)"
    else:
        crit = float(stats.chi2.ppf(alpha, n - 1))
        p = left
        print(f"臨界值 χ²_{{1−α}} = {crit:.4f}（卡方不對稱，不是取負號）；拒絕域 χ² ≤ {crit:.4f}")
        print(f"p 值 = Pr(χ² ≤ {chi:.4f}) = {p:.4f}")
        crit_code = f"crit = stats.chi2.ppf({fmt(alpha)}, df={nc} - 1)"
        p_code = f"p = stats.chi2.cdf(chi2, df={nc} - 1)"
    reject = p <= alpha
    print("結論：" + _conclusion(reject, h1, p, alpha))
    _print_code(f"{head}chi2 = ({nc} - 1) * {vc} / {fmt(sigma2_0)}\n{crit_code}\n{p_code}\nprint(chi2, crit, p)")
    return Result(stat=chi, p=p, crit=crit, reject=reject,
                  _summary=f"χ² = {chi:.4f}，p = {p:.4f}，{'拒絕 H₀' if reject else '不拒絕 H₀'}")


# ---------------------------------------------------------------- 比例

def _prop_inputs(x, n, p_hat, data, success, name):
    if data is not None:
        col = pd.Series(data).dropna()
        if success is None:
            raise ValueError("用原始資料時請給 success（算成功的那個值，例如 success=1）")
        cnt, nn = int((col == success).sum()), int(col.size)
        head = f"x = ({name} == {success!r}).sum()\nn = {name}.count()\np_hat = x / n\n"
        return cnt / nn, nn, head, "p_hat", "n", f"x = {cnt}，n = {nn}"
    if n is None:
        raise ValueError("請給 n（樣本數）")
    n = int(n)
    if p_hat is not None:
        return float(p_hat), n, "", fmt(p_hat), fmt(n), f"n = {n}"
    if x is None:
        raise ValueError("請給 x（成功次數）或 p_hat（樣本比例）")
    if 0 < x < 1 and not float(x).is_integer():
        raise ValueError(f"x 是成功的「次數」；{x} 看起來是比例，請改用 p_hat={x}")
    return x / n, n, "", f"{fmt(x)} / {fmt(n)}", fmt(n), f"x = {fmt(x)}，n = {n}"


def _check_np(n, p, label):
    a, b = n * p, n * (1 - p)
    ok = a >= 5 and b >= 5
    print(f"條件：n{label} = {a:.2f}、n(1 − {label[0:]}) = {b:.2f}，{'都 ≥ 5 ✔ 可以用常態近似' if ok else '有一個 < 5 ✘ 常態近似不準'}")
    return ok


def ci_prop(x=None, n=None, *, p_hat=None, data=None, success=None, conf=0.95, N=None, name="x", digits=4):
    """比例 p 的信賴區間（Ch12 續、HW13）：p̂ ± z_{α/2} √(p̂(1 − p̂)/n)。給 N 也會印出母體總數的區間。

    參數
        x, n     : 成功次數與樣本數（或用 p_hat= 直接給樣本比例）
        data     : 原始資料（Series），配合 success=（算成功的值，例如 1）
        N        : 母體大小 → 估計「有幾個」：N × [LCL, UCL]；n/N > 0.05 時標準誤乘有限母體修正
    例
        sk.ci_prop(97, 344)                                        # HW13 12.97：[0.2344, 0.3295]
        sk.ci_prop(data=df['Masks'], success=1, N=30706072, name="df['Masks']")   # HW13 12.106
    """
    a = _alpha_from_conf(conf)
    ph, n, head, pc, nc, given = _prop_inputs(x, n, p_hat, data, success, name)
    print(f"{given}，p̂ = {ph:.4f}")
    _check_np(n, ph, "p̂")
    k, fpc_note, fpc_code = _fpc(n, N)
    if fpc_note:
        print(fpc_note)
    z = float(stats.norm.isf(a / 2))
    se = math.sqrt(ph * (1 - ph) / n) * k
    half = z * se
    lo, hi = ph - half, ph + half
    print(f"區間用 p̂ 算標準誤：√(p̂(1 − p̂)/n) = {se / k:.4f}{f' × {k:.4f} = {se:.4f}' if k != 1 else ''}")
    print(f"z_{{α/2}} = {z:.4f}，誤差界限 = {half:.4f}")
    print(f"p 的 {fmt(conf * 100)}% 信賴區間：[{lo:.{digits}f}, {hi:.{digits}f}]")
    code = (f"{head}" if head else f"p_hat = {pc}\n") + f"z = stats.norm.isf({fmt(a)} / 2)\n" + \
        f"half = z * (p_hat * (1 - p_hat) / {nc}) ** 0.5{fpc_code}\nprint(p_hat - half, p_hat + half)"
    res = Result(lower=lo, upper=hi, half=half, p_hat=ph, se=se, _summary=f"[{lo:.{digits}f}, {hi:.{digits}f}]")
    if N:
        print(f"母體共 N = {fmt(N)}：總數的區間 = N × [LCL, UCL] = [{N * lo:,.{digits}f}, {N * hi:,.{digits}f}]")
        code += f"\nprint({fmt(N)} * (p_hat - half), {fmt(N)} * (p_hat + half))"
        res.update(total_lower=N * lo, total_upper=N * hi)
        res["_summary"] += f"；總數 [{N * lo:,.{digits}f}, {N * hi:,.{digits}f}]"
    _print_code(code)
    return res


def test_prop(x=None, n=None, *, p0, p_hat=None, data=None, success=None, alpha=0.05, tail="two", name="x"):
    """比例 p 的 z 檢定（Ch12 續）：z = (p̂ − p₀) / √(p₀(1 − p₀)/n)。檢定用 p₀ 算標準誤（區間才用 p̂）。

    例
        sk.test_prop(58, 400, p0=0.12, alpha=0.1, tail='right')    # 多倫多報紙：z = 1.5386，p = .0619
        sk.test_prop(30, 200, p0=0.2, tail='left')                  # z = −1.77
    """
    t = _tail(tail)
    ph, n, head, pc, nc, given = _prop_inputs(x, n, p_hat, data, success, name)
    h0, h1 = _hyp("p", p0, t)
    print(f"{h0}　{h1}（{_TAIL_NAME[t]}）　{given}，p̂ = {ph:.4f}")
    _check_np(n, p0, "p₀")
    se = math.sqrt(p0 * (1 - p0) / n)
    z = (ph - p0) / se
    print(f"檢定用 p₀ 算標準誤：√(p₀(1 − p₀)/n) = √({fmt(p0)} × {fmt(1 - p0)} / {n}) = {se:.4f}")
    print(f"z = (p̂ − p₀) / 標準誤 = ({ph:.4f} − {fmt(p0)}) / {se:.4f} = {z:.4f}")
    if t == "two":
        crit, p = float(stats.norm.isf(alpha / 2)), float(2 * stats.norm.sf(abs(z)))
        print(f"臨界值 ±z_{{α/2}} = ±{crit:.4f}；p 值 = 2 × Pr(Z ≥ |{z:.4f}|) = {p:.4f}")
        crit_code, p_code = f"crit = stats.norm.isf({fmt(alpha)} / 2)", "p = 2 * stats.norm.sf(abs(z))"
    elif t == "right":
        crit, p = float(stats.norm.isf(alpha)), float(stats.norm.sf(z))
        print(f"臨界值 z_α = {crit:.4f}；p 值 = Pr(Z ≥ {z:.4f}) = {p:.4f}")
        crit_code, p_code = f"crit = stats.norm.isf({fmt(alpha)})", "p = stats.norm.sf(z)"
    else:
        crit, p = float(stats.norm.isf(alpha)), float(stats.norm.cdf(z))
        print(f"臨界值 −z_α = {-crit:.4f}；p 值 = Pr(Z ≤ {z:.4f}) = {p:.4f}")
        crit_code, p_code = f"crit = -stats.norm.isf({fmt(alpha)})", "p = stats.norm.cdf(z)"
    reject = p <= alpha
    print("結論：" + _conclusion(reject, h1, p, alpha))
    code = (f"{head}" if head else f"p_hat = {pc}\n") + \
        f"z = (p_hat - {fmt(p0)}) / ({fmt(p0)} * (1 - {fmt(p0)}) / {nc}) ** 0.5\n{crit_code}\n{p_code}\nprint(z, crit, p)"
    _print_code(code)
    return Result(stat=z, p=p, crit=crit, reject=reject, p_hat=ph,
                  _summary=f"z = {z:.4f}，p = {p:.4f}，{'拒絕 H₀' if reject else '不拒絕 H₀'}")


def Phat(p, n, N=None):
    """樣本比例 p̂ 的抽樣分布（Ch9）：p̂ ≈ ND(p, √(p(1 − p)/n))，np、n(1 − p) 都 ≥ 5 時。

    回傳 sk.Normal 物件，可以接著 .P('X < 0.45')；N 給了且 n/N > 0.05 時乘有限母體修正。
    例
        sk.Phat(0.5, 600).P('X < 0.45')          # HW09 9.56：0.0071
        sk.Phat(0.13, 400).P('X >= 0.15')        # HW09 9.61
    """
    from .dist import NormalDist
    _check_np(n, p, "p")
    k, fpc_note, fpc_code = _fpc(n, N)
    if fpc_note:
        print(fpc_note)
    se = math.sqrt(p * (1 - p) / n) * k
    how = (f"p̂ ~ ND(p, √(p(1 − p)/n)) = ND({fmt(p)}, √({fmt(p)} × {fmt(1 - p)} / {fmt(n)}))"
           f"{f' × {k:.4f}' if k != 1 else ''} = ND({fmt(p)}, {se:.4f})")
    d = NormalDist(p, se, kw=f"loc={fmt(p)}, scale=({fmt(p)} * (1 - {fmt(p)}) / {fmt(n)}) ** 0.5{fpc_code}", how=how)
    print(how)
    print(f"程式碼：stats.norm.cdf(x=..., {d.kw})")
    return d


# ---------------------------------------------------------------- β、檢定力、樣本數

def _beta(mu0, mu1, sigma, n, alpha, t):
    se = sigma / math.sqrt(n)
    if t == "right":
        xc = mu0 + stats.norm.isf(alpha) * se
        return float(stats.norm.cdf((xc - mu1) / se)), xc
    if t == "left":
        xc = mu0 - stats.norm.isf(alpha) * se
        return float(stats.norm.sf((xc - mu1) / se)), xc
    z = stats.norm.isf(alpha / 2)
    lo, hi = mu0 - z * se, mu0 + z * se
    return float(stats.norm.cdf((hi - mu1) / se) - stats.norm.cdf((lo - mu1) / se)), (lo, hi)


def type2(mu0, mu1, sigma, n, alpha=0.05, tail=None):
    """第二型錯誤的機率 β 與檢定力 1 − β（Ch11，σ 已知）。三步驟：
    ① 在 H₀（μ = μ₀）下用 α 找出拒絕域（換成 x̄ 的尺度）② 指定真實 μ = μ₁ ③ 算 x̄「沒落進拒絕域」的機率。

    參數
        tail : 不給的話 μ₁ > μ₀ 當右尾、μ₁ < μ₀ 當左尾；雙尾要寫 tail='two'
    例
        sk.type2(mu0=170, mu1=180, sigma=65, n=400)                    # 帳單：β = .0761
        sk.type2(mu0=22, mu1=21, sigma=6, n=220, alpha=0.1)            # FedEx（左尾）：β = .1169
        sk.type2(mu0=17.09, mu1=18, sigma=3.87, n=100, tail='two')     # AT&T：β = .3477
    """
    t = _tail(tail) if tail else ("right" if mu1 > mu0 else "left")
    beta, xc = _beta(mu0, mu1, sigma, n, alpha, t)
    se = sigma / math.sqrt(n)
    a, s, nn, m0, m1 = fmt(alpha), fmt(sigma), fmt(n), fmt(mu0), fmt(mu1)
    print(f"{_TAIL_NAME[t]}檢定，μ₀ = {m0}，σ = {s}，n = {nn}，α = {a}；標準誤 σ/√n = {se:.4f}")
    if t == "right":
        print(f"① 拒絕域：x̄ ≥ x̄C = μ₀ + z_α · σ/√n = {m0} + {stats.norm.isf(alpha):.4f} × {se:.4f} = {xc:.4f}")
        print(f"② 真實 μ = {m1}　③ β = Pr(x̄ < {xc:.4f} | μ = {m1}) = Pr(Z < {(xc - mu1) / se:.4f}) = {beta:.4f}")
        code = (f"xc = {m0} + stats.norm.isf({a}) * {s} / {nn} ** 0.5\n"
                f"beta = stats.norm.cdf((xc - {m1}) / ({s} / {nn} ** 0.5))")
    elif t == "left":
        print(f"① 拒絕域：x̄ ≤ x̄C = μ₀ − z_α · σ/√n = {m0} − {stats.norm.isf(alpha):.4f} × {se:.4f} = {xc:.4f}")
        print(f"② 真實 μ = {m1}　③ β = Pr(x̄ > {xc:.4f} | μ = {m1}) = Pr(Z > {(xc - mu1) / se:.4f}) = {beta:.4f}"
              "（左尾的 β 是 x̄ 大於臨界值）")
        code = (f"xc = {m0} - stats.norm.isf({a}) * {s} / {nn} ** 0.5\n"
                f"beta = stats.norm.sf((xc - {m1}) / ({s} / {nn} ** 0.5))")
    else:
        lo, hi = xc
        print(f"① 拒絕域：x̄ ≤ {lo:.4f} 或 x̄ ≥ {hi:.4f}（μ₀ ± z_{{α/2}} · σ/√n）")
        print(f"② 真實 μ = {m1}　③ β = Pr({lo:.4f} < x̄ < {hi:.4f} | μ = {m1}) = {beta:.4f}")
        code = (f"se = {s} / {nn} ** 0.5\nz = stats.norm.isf({a} / 2)\n"
                f"beta = stats.norm.cdf(({m0} + z * se - {m1}) / se) - stats.norm.cdf(({m0} - z * se - {m1}) / se)")
    print(f"檢定力 = 1 − β = {1 - beta:.4f}")
    _print_code(code + "\nprint(beta, 1 - beta)")
    return Result(beta=beta, power=1 - beta, xbar_crit=xc, _summary=f"β = {beta:.4f}，檢定力 = {1 - beta:.4f}")


def oc_curve(mu0, sigma, n, alpha=0.05, tail="right", mu=None, power=False, ax=None):
    """OC 曲線（β 對真實 μ）或檢定力曲線（1 − β），可以同時畫好幾個 n（HW11 11.71）。

    參數
        n      : 樣本數，或樣本數的 list，例如 [10, 50, 100]
        mu     : 橫軸的真實 μ 範圍（不給就自動取 μ₀ 附近）
        power  : True 畫檢定力曲線 1 − β
    回傳
        ax
    例
        sk.oc_curve(mu0=400, sigma=50, n=[10, 50, 100])
    """
    t = _tail(tail)
    ns = list(n) if np.iterable(n) else [n]
    se_max = sigma / math.sqrt(min(ns))
    if mu is None:
        span = 4 * se_max
        mu = {"right": np.linspace(mu0, mu0 + span, 201), "left": np.linspace(mu0 - span, mu0, 201),
              "two": np.linspace(mu0 - span, mu0 + span, 301)}[t]
    mu = np.asarray(mu, float)
    ax = new_ax(ax, figsize=(8, 5))
    for k in ns:
        b = np.array([_beta(mu0, m, sigma, k, alpha, t)[0] for m in mu])
        ax.plot(mu, 1 - b if power else b, lw=2, label=f"n = {k}")
    ax.axvline(mu0, color="grey", ls="--", lw=1)
    ax.set_xlabel("真實的母體平均數 μ")
    ax.set_ylabel("檢定力 1 − β" if power else "β = Pr(第二型錯誤)")
    ax.set_title(f"{'檢定力曲線' if power else 'OC 曲線'}（{_TAIL_NAME[t]}，μ₀ = {fmt(mu0)}，α = {fmt(alpha)}）")
    ax.set_ylim(0, 1.02)
    ax.legend()
    which = "1 - beta" if power else "beta"
    if t == "right":
        bl = "beta = stats.norm.cdf((xc - mu) / se)"
        xl = f"xc = {fmt(mu0)} + stats.norm.isf({fmt(alpha)}) * se"
    elif t == "left":
        bl = "beta = stats.norm.sf((xc - mu) / se)"
        xl = f"xc = {fmt(mu0)} - stats.norm.isf({fmt(alpha)}) * se"
    else:
        xl = f"lo, hi = {fmt(mu0)} - stats.norm.isf({fmt(alpha)} / 2) * se, {fmt(mu0)} + stats.norm.isf({fmt(alpha)} / 2) * se"
        bl = "beta = stats.norm.cdf((hi - mu) / se) - stats.norm.cdf((lo - mu) / se)"
    print(f"β(μ) = 真實平均數是 μ 時，沒拒絕 H₀ 的機率；n 越大曲線降得越快（檢定力越高）")
    _print_code(f"mu = np.linspace({mu[0]:g}, {mu[-1]:g}, 201)\nfor n in {ns}:\n"
                f"    se = {fmt(sigma)} / n ** 0.5\n    {xl}\n    {bl}\n"
                f"    plt.plot(mu, {which}, label=f'n = {{n}}')\n"
                f"plt.xlabel('True mean μ')\nplt.ylabel('{'Power' if power else 'β = P(Type II error)'}')\n"
                f"plt.title('{'Power curve' if power else 'Operating characteristic curve'}')\nplt.legend()\nplt.show()")
    return ax


def sample_size_test(mu0, mu1, sigma, alpha=0.05, beta=0.10, tail=None):
    """假設檢定要多大的樣本，才能同時控制 α 與 β（Ch11 §10）：n = ((z_α + z_β) σ / (μ₁ − μ₀))²，無條件進位。

    雙尾用 z_{α/2} 取代 z_α。
    例
        sk.sample_size_test(mu0=170, mu1=180, sigma=65, alpha=0.05, beta=0.10)   # 帳單：362
        sk.sample_size_test(mu0=22, mu1=21, sigma=6, alpha=0.1, beta=0.1)        # FedEx：237
    """
    t = _tail(tail) if tail else ("right" if mu1 > mu0 else "left")
    za = float(stats.norm.isf(alpha / 2 if t == "two" else alpha))
    zb = float(stats.norm.isf(beta))
    raw = ((za + zb) * sigma / (mu1 - mu0)) ** 2
    n = math.ceil(raw - 1e-12)
    zname = "z_{α/2}" if t == "two" else "z_α"
    print(f"{zname} = {za:.4f}，z_β = {zb:.4f}")
    print(f"n = (({zname} + z_β) σ / (μ₁ − μ₀))² = (({za:.4f} + {zb:.4f}) × {fmt(sigma)} / ({fmt(mu1)} − {fmt(mu0)}))² "
          f"= {raw:.4f}　→　無條件進位 n = {n}")
    a_code = f"{fmt(alpha)} / 2" if t == "two" else fmt(alpha)
    _print_code(f"z_a = stats.norm.isf({a_code})\nz_b = stats.norm.isf({fmt(beta)})\n"
                f"n = math.ceil(((z_a + z_b) * {fmt(sigma)} / ({fmt(mu1)} - {fmt(mu0)})) ** 2)")
    return n


def sample_size_prop(margin, conf=0.95, p=None):
    """估計比例要多大的樣本（Ch12 續 §10）：n = (z_{α/2} √(p̂(1 − p̂)) / W)²，無條件進位。

    參數
        margin : 誤差界限 W（「3 個百分點」要寫 0.03）
        p      : 事前的 p̂（試查、過去的資料）；不給就用 0.5（最保守、n 最大）
    例
        sk.sample_size_prop(0.03)          # 1067.11 → 1068
    """
    a = _alpha_from_conf(conf)
    if margin >= 1:
        raise ValueError(f"margin 是比例，例如 3 個百分點要寫 0.03，不是 {margin}")
    if p is None:
        p = 0.5
        print("沒有事前的 p̂ → 用 p̂ = 0.5（p̂(1 − p̂) 最大，樣本數最保守）")
    z = float(stats.norm.isf(a / 2))
    raw = (z * math.sqrt(p * (1 - p)) / margin) ** 2
    n = math.ceil(raw - 1e-12)
    print(f"n = (z_{{α/2}} √(p̂(1 − p̂)) / W)² = ({z:.4f} × √({fmt(p)} × {fmt(1 - p)}) / {fmt(margin)})² "
          f"= {raw:.4f}　→　無條件進位 n = {n}")
    _print_code(f"z = stats.norm.isf({fmt(a)} / 2)\nn = math.ceil((z * ({fmt(p)} * (1 - {fmt(p)})) ** 0.5 / {fmt(margin)}) ** 2)")
    return n


# ---------------------------------------------------------------- 抽樣（Ch8、HW08）

def stratified_sample(df, by, n, seeds=None, show=True):
    """分層抽樣，比例配置（Ch8、HW08）：每一層抽 n × N_h / N 個（四捨五入），每層用自己的亂數種子。

    參數
        df     : 母體（DataFrame）
        by     : 分層的欄位，例如 'Gender'
        n      : 總樣本數
        seeds  : 每一層的 random_state：list（依層的值由小到大排序對應）或 dict {層: seed}
    回傳
        合併後的樣本（DataFrame）
    例
        sample = sk.stratified_sample(df, 'Gender', 600, seeds=[14561, 25971])   # F、M
        sample['Fruit and Vegetables'].mean()
    """
    groups = sorted(df[by].dropna().unique().tolist())
    if seeds is None:
        seeds = [None] * len(groups)
    if not isinstance(seeds, dict):
        seeds = list(seeds)
        if len(seeds) != len(groups):
            raise ValueError(f"{by} 有 {len(groups)} 層（{groups}），但給了 {len(seeds)} 個 seed")
        seeds = dict(zip(groups, seeds))
    N = int(df[by].notna().sum())
    sizes = {g: int(round(n * int((df[by] == g).sum()) / N)) for g in groups}
    parts = [df[df[by] == g].sample(n=sizes[g], random_state=seeds.get(g)) for g in groups]
    sample = pd.concat(parts)
    if show:
        table = pd.DataFrame({"母體人數 N_h": [int((df[by] == g).sum()) for g in groups],
                              "比例 N_h/N": [round(int((df[by] == g).sum()) / N, 4) for g in groups],
                              "樣本數 n_h": [sizes[g] for g in groups],
                              "seed": [seeds.get(g) for g in groups]}, index=pd.Index(groups, name=by))
        print(f"分層抽樣（比例配置）：n_h = n × N_h / N，n = {n}，N = {N}")
        print(table.to_string())
        if sum(sizes.values()) != n:
            print(f"⚠ 四捨五入後總數是 {sum(sizes.values())}，不是 {n}；照題目要求調整某一層的人數")
        lines = [f"sizes = ({n} * df[{by!r}].value_counts() / len(df)).round().astype(int)"]
        for i, g in enumerate(groups, 1):
            lines.append(f"part{i} = df[df[{by!r}] == {g!r}].sample(n=sizes[{g!r}], random_state={seeds.get(g)})")
        lines.append(f"sample = pd.concat([{', '.join(f'part{i}' for i in range(1, len(groups) + 1))}])")
        _print_code("\n".join(lines))
    return sample


def systematic_sample(df, n, start, show=True):
    """系統抽樣（Ch8 §7）：間隔 k = N / n，從第 start 個（1 起算）開始每隔 k 個抽 1 個。

    例
        sk.systematic_sample(df, 30, start=18)     # N = 900 → k = 30：第 18、48、78…筆
    """
    N = len(df)
    k = N // n
    if not 1 <= start <= k:
        raise ValueError(f"起點 start 要在 1 到 k = {k} 之間")
    rows = [start - 1 + k * i for i in range(n)]
    if show:
        print(f"k = N / n = {N} / {n} = {N / n:g}{'（不是整數，取整數 ' + str(k) + '）' if N % n else ''}")
        print(f"抽第 {', '.join(str(r + 1) for r in rows[:5])}{', …' if n > 5 else ''} 筆")
        _print_code(f"k = {N} // {n}\nsample = df.iloc[{start - 1}::k].head({n})")
    return df.iloc[rows]


def sampling_error(population, samples, stat="mean"):
    """抽樣誤差 = 統計量 − 參數（Ch8 §9、HW08 (5)）。

    參數
        population : 母體資料（Series）
        samples    : 一個樣本（Series），或 {名稱: 樣本} 的 dict，例如 {'簡單隨機': s1, '依性別分層': s2}
        stat       : 'mean' 或 'std'（樣本用 ddof=1、母體用 ddof=0）
    回傳
        DataFrame
    例
        sk.sampling_error(df['Fruit and Vegetables'], {'SRS': s1, 'Gender': s2, 'Age': s3})
    """
    if not isinstance(samples, dict):
        samples = {"樣本": samples}
    pop = pd.Series(population).dropna()
    if stat == "mean":
        param, f, code = pop.mean(), (lambda s: pd.Series(s).mean()), "sample.mean() - population.mean()"
    elif stat == "std":
        param, f, code = pop.std(ddof=0), (lambda s: pd.Series(s).std(ddof=1)), \
            "sample.std(ddof=1) - population.std(ddof=0)"
    else:
        raise ValueError("stat 要是 'mean' 或 'std'")
    rows = {k: {"統計量": round(f(s), 4), "參數": round(param, 4), "抽樣誤差": round(f(s) - param, 4),
                "|誤差|": round(abs(f(s) - param), 4)} for k, s in samples.items()}
    table = pd.DataFrame(rows).T
    print(f"抽樣誤差 = 統計量 − 參數（{'平均數' if stat == 'mean' else '標準差'}）；樣本越大，抽樣誤差通常越小")
    print("程式碼：" + code)
    return table


# ---------------------------------------------------------------- 圖：拒絕域

def plot_test(stat, tail="two", alpha=0.05, df=None, ax=None):
    """畫出 z 或 t 分布、拒絕域（塗色）與檢定統計量的位置（df 不給就是標準常態）。

    例
        r = sk.test_mean(xbar=52, s=15, n=25, mu0=50, alpha=0.1)
        sk.plot_test(r.stat, 'two', 0.1, df=24)
    """
    t = _tail(tail)
    dist = stats.norm() if df is None else stats.t(df)
    lim = max(4, abs(stat) + 1)
    x = np.linspace(-lim, lim, 400)
    ax = new_ax(ax, figsize=(8, 4.5))
    ax.plot(x, dist.pdf(x), color="black", lw=1.5)
    if t == "two":
        c = dist.isf(alpha / 2)
        regions = [(x <= -c), (x >= c)]
    elif t == "right":
        c = dist.isf(alpha)
        regions = [(x >= c)]
    else:
        c = dist.isf(alpha)
        regions = [(x <= -c)]
    for m in regions:
        ax.fill_between(x[m], dist.pdf(x[m]), color=HIGHLIGHT, alpha=0.5, label="拒絕域" if m is regions[0] else None)
    ax.axvline(stat, color=ACCENT, lw=2, label=f"檢定統計量 = {stat:.4f}")
    ax.set_xlabel("z" if df is None else f"t（ν = {df}）")
    ax.set_ylabel("機率密度")
    ax.set_title(f"{_TAIL_NAME[t]}檢定，α = {fmt(alpha)}")
    ax.legend()
    return ax
