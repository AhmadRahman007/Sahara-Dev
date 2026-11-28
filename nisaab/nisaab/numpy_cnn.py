"""Portable CPU implementation for environments without PyTorch.

The optional conversion function copies the learned convolution kernels to the
PyTorch network. Gradients are derived from softmax cross entropy through max
pooling, the winning convolution windows, and the character embedding table.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from .classifier import encode,network
from .categories import CATEGORIES


def initialize(seed):
    rng=np.random.default_rng(seed)
    weights={k:rng.normal(0,scale,shape).astype('f') for k,scale,shape in [
        ('embedding',.2,(98,16)),('kernel',.12,(4,16,48)),('head',.12,(53,len(CATEGORIES)))]}
    weights['embedding'][0]=0
    weights['bias']=np.zeros(48,'f')
    weights['out_bias']=np.zeros(len(CATEGORIES),'f')
    return weights

def forward(w,x,n):
    embeddings=w['embedding'][x]
    windows=sliding_window_view(embeddings,4,axis=1).transpose(0,1,3,2)
    conv=windows.reshape(len(x),-1,64)@w['kernel'].reshape(64,48)+w['bias']
    positions=conv.argmax(axis=1)
    pooled=np.take_along_axis(conv,positions[:,None,:],axis=1)[:,0,:].clip(0)
    features=np.concatenate((pooled,n),axis=1)
    logits=features@w['head']+w['out_bias']
    return logits,(features,positions)

def softmax(logits):
    exp=np.exp(logits-logits.max(axis=1,keepdims=True))
    return exp/exp.sum(axis=1,keepdims=True)

def gradients(w,x,n,y):
    logits,(features,pos)=forward(w,x,n)
    err=softmax(logits)
    err[np.arange(len(y)),y]-=1
    err/=len(y)
    upstream=(err@w['head'][:48].T)*(features[:,:48]>0)
    g={'head':features.T@err,'out_bias':err.sum(axis=0),'bias':upstream.sum(axis=0),
       'kernel':np.zeros_like(w['kernel']),'embedding':np.zeros_like(w['embedding'])}
    for offset in range(4):
        symbols=x[np.arange(len(y))[:,None],pos+offset]
        picked=w['embedding'][symbols]
        g['kernel'][offset]=np.einsum('bf,bfe->ef',upstream,picked)
        contribution=upstream[:,:,None]*w['kernel'][offset].T[None,:,:]
        np.add.at(g['embedding'],symbols.ravel(),contribution.reshape(-1,16))
    g['embedding'][0]=0
    return g

def predict(w,rows):
    x,n=encode(rows)
    return np.concatenate([softmax(forward(w,x[i:i+64],n[i:i+64])[0]) for i in range(0,len(rows),64)])

def train_numpy(rows,labels,valid,valid_labels,seed,epochs=8):
    x,n=encode(rows)
    y=np.array([CATEGORIES.index(c) for c in labels])
    vy=np.array([CATEGORIES.index(c) for c in valid_labels])
    w=initialize(seed)
    rng=np.random.default_rng(seed)
    m={k:np.zeros_like(v) for k,v in w.items()}
    v={k:np.zeros_like(p) for k,p in w.items()}
    step=0
    best=-1
    for epoch in range(epochs):
        order=rng.permutation(len(rows))
        for idx in np.array_split(order,(len(order)+63)//64):
            step+=1
            grad=gradients(w,x[idx],n[idx],y[idx])
            for k in w:
                m[k]=.9*m[k]+.1*grad[k]
                v[k]=.999*v[k]+.001*grad[k]**2
                w[k]-=.004*(m[k]/(1-.9**step))/(np.sqrt(v[k]/(1-.999**step))+1e-8)
        acc=np.mean(predict(w,valid).argmax(axis=1)==vy)
        if acc>best:
            best=acc
            chosen={k:a.copy() for k,a in w.items()}
    return chosen

def to_torch(w):
    import torch
    model=network()
    state={'embedding.weight':w['embedding'],'conv.weight':w['kernel'].transpose(2,1,0),
           'conv.bias':w['bias'],'head.weight':w['head'].T,'head.bias':w['out_bias']}
    model.load_state_dict({k:torch.from_numpy(v.copy()) for k,v in state.items()})
    return model.eval()
