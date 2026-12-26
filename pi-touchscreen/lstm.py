"""Small, genuine NumPy LSTM. Direct 1/6/24h temperature, humidity and pressure forecasts."""
import numpy as np

HORIZONS = (1, 6, 24)
LOOKBACK = 24
FEATURES = ("temperature", "humidity", "pressure")

def windows(history):
    """Require uninterrupted hourly samples across the input AND forecast horizon."""
    x, y, t, end = [], [], [], []
    for i in range(LOOKBACK-1, len(history)-max(HORIZONS)):
        seq = history[i-LOOKBACK+1:i+max(HORIZONS)+1]
        if any(b["t"]-a["t"] != 3600 for a,b in zip(seq,seq[1:])):
            continue
        inp = [[r.get(k) for k in FEATURES] for r in seq[:LOOKBACK]]
        out = [[seq[LOOKBACK-1+h].get(k) for k in FEATURES] for h in HORIZONS]
        a, b = np.array(inp, dtype=float), np.array(out, dtype=float)
        if np.isfinite(a).all() and np.isfinite(b).all():
            x.append(a); y.append(b); t.append(history[i]["t"]); end.append(seq[-1]["t"])
    return np.array(x), np.array(y), np.array(t), np.array(end)

def init(rng, hidden=16, output_count=len(HORIZONS)*len(FEATURES), input_count=len(FEATURES)):
    d = input_count
    p = {"W": rng.normal(0, (d+hidden)**-.5, (d+hidden, 4*hidden)),
         "b": np.zeros(4*hidden), "V": rng.normal(0, hidden**-.5, (hidden,output_count)),
         "a": np.zeros(output_count)}
    p["b"][hidden:2*hidden] = 1 # forget bias
    return p

def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x,-40,40)))

def forward(p, x, cache=False):
    n, _, d = x.shape
    hidden = p["V"].shape[0]
    h = np.zeros((n, hidden)); c = h.copy(); states = []
    for step in x.transpose(1,0,2):
        q = np.concatenate([step,h],axis=1)
        i,f,g,o = np.split(q@p["W"]+p["b"],4,axis=1)
        i,f,o = sigmoid(i),sigmoid(f),sigmoid(o)
        g = np.tanh(g); old = c
        c = f*c+i*g; h = o*np.tanh(c)
        if cache: states.append((q,i,f,g,o,old,c))
    result = h@p["V"]+p["a"]
    return (result, states, h) if cache else result

def grad(p, x, y):
    pred, states, h = forward(p,x,True)
    dy = 2*(pred-y)/pred.size
    grads = {"V":h.T@dy, "a":dy.sum(0), "W":np.zeros_like(p["W"]), "b":np.zeros_like(p["b"])}
    dh = dy@p["V"].T; dc = np.zeros_like(dh)
    for q,i,f,g,o,old,c in reversed(states):
        tanhc = np.tanh(c)
        do = dh*tanhc*o*(1-o)
        dc = dc+dh*o*(1-tanhc*tanhc)
        di = dc*g*i*(1-i); df = dc*old*f*(1-f); dg = dc*i*(1-g*g)
        dz = np.concatenate([di,df,dg,do],axis=1)
        grads["W"] += q.T@dz; grads["b"] += dz.sum(0)
        dh = (dz@p["W"].T)[:,x.shape[-1]:]; dc = dc*f
    norm = np.sqrt(sum((v*v).sum() for v in grads.values()))
    return {k:v*min(1,1/(norm+1e-9)) for k,v in grads.items()}

def train(x, y, epochs=100, seed=42):
    rng = np.random.default_rng(seed); p=init(rng, output_count=int(np.prod(y.shape[1:])), input_count=x.shape[-1])
    m={k:np.zeros_like(v) for k,v in p.items()}; v={k:np.zeros_like(a) for k,a in p.items()}; step=0
    y=y.reshape(len(y),-1)
    for epoch in range(epochs):
        indices=rng.permutation(len(x))
        for j in range(0,len(x),32):
            ii=indices[j:j+32]; g=grad(p,x[ii],y[ii]); step+=1
            for k in p:
                m[k]=.9*m[k]+.1*g[k]; v[k]=.999*v[k]+.001*g[k]**2
                p[k] -= .001*(m[k]/(1-.9**step))/(np.sqrt(v[k]/(1-.999**step))+1e-8)
        if (epoch+1)%20==0 or epoch==0:
            print(f"Epoch {epoch+1}/{epochs}: normalized MSE {np.mean((forward(p,x)-y)**2):.4f}",flush=True)
    return p

def predict(p, x, mean, scale):
    d = x.shape[-1]
    return forward(p,(x-mean)/scale).reshape(-1,p["V"].shape[1]//d,d)*scale+mean
