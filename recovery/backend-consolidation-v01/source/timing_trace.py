"""Per-command full-lookahead timing, checked against the preserved estimator."""
import copy,math
import numpy as np
from engine import prepare_timing,estimate_prepared

def trace(commands,profile,acceleration=(1500,600,1000)):
    axes=acceleration;rates=profile.data['machine']['axis_max_rate_mm_min'];jd=.01;n=len(commands);duration=np.zeros(n);shape={};batch=[];pos=np.array(profile.data['machine']['start_work_xyz'],float)
    def flush():
        if not batch:return
        v2=np.zeros(len(batch)+1)
        for i in range(1,len(batch)):
            _,l0,u0,s0,a0=batch[i-1];_,l,u,s,a=batch[i];cos=float(np.clip(np.dot(u0,u),-1,1));cap=min(s0,s)**2
            if cos<-.999999:cap=0.
            elif cos<=.999999:
                delta=u-u0;norm=np.linalg.norm(delta);ja=min(ac*norm/abs(v) for ac,v in zip(axes,delta) if v);half=math.sqrt(.5*(1+cos));cap=min(cap,ja*jd*half/(1-half))
            v2[i]=cap
        for i in range(len(batch)-1,-1,-1):v2[i]=min(v2[i],v2[i+1]+2*batch[i][4]*batch[i][1])
        for i in range(len(batch)):v2[i+1]=min(v2[i+1],v2[i]+2*batch[i][4]*batch[i][1])
        for i,(index,l,u,s,a) in enumerate(batch):
            entry,exit=math.sqrt(v2[i]),math.sqrt(v2[i+1]);peak=min(s,math.sqrt(max(0,a*l+(v2[i]+v2[i+1])/2)));up=max(0,(peak*peak-entry*entry)/(2*a));down=max(0,(peak*peak-exit*exit)/(2*a));cruise=max(0,l-up-down);sec=(2*peak-entry-exit)/a+cruise/peak;duration[index]=sec;shape[index]=(l,entry,exit,peak,a,up,down,sec)
        batch.clear()
    for i,c in enumerate(commands):
        if c.kind=='move':
            q=np.asarray(c.xyz);l=float(np.linalg.norm(q-pos))
            if l>1e-12:
                u=(q-pos)/l;feed=min(c.feed_mm_min,*[rate/abs(v) for rate,v in zip(rates,u) if v]);a=min(ac/abs(v) for ac,v in zip(axes,u) if v);batch.append((i,l,u,feed/60,a))
            pos=q
        elif c.kind in ['dwell','pause']:flush();duration[i]=c.seconds or 0.
    flush();cumulative=np.r_[0,np.cumsum(duration)];m=copy.deepcopy(profile.data['machine']);m['axis_acceleration_mm_s2']=list(acceleration);m['junction_deviation_mm']=jd;expected=estimate_prepared(prepare_timing(commands,profile),m)['acceleration_sensitive_seconds'];assert abs(cumulative[-1]-expected)<2e-7,(cumulative[-1],expected)
    return cumulative,shape

def fraction_time(shape,fraction):
    l,entry,exit,peak,a,up,down,total=shape;s=l*fraction
    if s<=up:return (math.sqrt(max(0,entry*entry+2*a*s))-entry)/a
    if s>=l-down:return total-(math.sqrt(max(0,exit*exit+2*a*(l-s)))-exit)/a
    return (peak-entry)/a+(s-up)/peak
