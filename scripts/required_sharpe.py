"""The whole problem in one equation, verified by Monte Carlo.

For a symmetric +/-b barrier on a series with drift m, vol s:
    P(win) = 1/(1+exp(-2mb/s^2)),  E[T] = (b/m)*tanh(mb/s^2)
Setting P(win)=0.5^(1/3)=0.7937 requires 2mb/s^2 = 1.3474, which gives
    b     = 1.3474*s/(2S)            (S = Sharpe = m/s)
    E[T]  = 0.3957/S^2   years   ->  S_required = 0.629/sqrt(T)
"""
import numpy as np
from math import log, sqrt, tanh, exp
need = log(0.5**(1/3)/(1-0.5**(1/3)))
print(f"required 2mb/s^2 = {need:.4f}\n")
print("VERIFY by simulating drifted random walks to a +/-b bracket:")
print(f"{'Sharpe':>7}{'vol':>7}{'b':>8}{'p_win MC':>10}{'p_win fml':>11}{'E[T] MC':>9}{'E[T] fml':>10}{'0.396/S^2':>11}")
rng=np.random.default_rng(1); dt=1/252
for S,s in [(0.5,0.15),(0.75,0.12),(1.0,0.10),(1.5,0.10),(2.0,0.08)]:
    m=S*s; b=need*s*s/(2*m)
    wins=0; Ts=[]; N=6000
    for _ in range(N):
        x=0.0
        for k in range(1,60001):
            x+=m*dt+s*sqrt(dt)*rng.standard_normal()
            if x>=b: wins+=1; Ts.append(k*dt); break
            if x<=-b: Ts.append(k*dt); break
    fml=1/(1+exp(-2*m*b/s**2)); ET=(b/m)*tanh(m*b/s**2)
    print(f"{S:>7.2f}{s:>7.1%}{b:>8.1%}{wins/N:>10.1%}{fml:>11.1%}{np.mean(Ts):>9.2f}{ET:>10.2f}{0.3957/S**2:>11.2f}")

print("\n" + "="*72)
print("THE ANSWER, in one line:")
print("  required annualised Sharpe  ~  0.63 / sqrt(holding period in years)")
print("  bracket width               ~  1.07 * sigma * sqrt(holding period)")
print("="*72)
print(f"\n{'you hold each trade for':<26}{'Sharpe you need':>17}   verdict")
print("-"*78)
for lbl,T in [("1 day (day trading)",1/252),("1 week",1/52),("1 month",1/12),
              ("3 months",0.25),("6 months",0.5),("1 year",1.0),("2 years",2.0)]:
    S=0.629/sqrt(T)
    v=("impossible" if S>5 else "no fund on earth" if S>3 else
       "top-decile quant fund" if S>1.5 else "a good systematic fund" if S>0.9 else
       "a plain diversified portfolio")
    print(f"{lbl:<26}{S:>17.2f}   {v}")
