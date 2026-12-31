"""Speech engine, independent evidence and source-take review."""
import os,re,json,sys,time,subprocess,shutil
from pathlib import Path
import numpy as np
from rapidfuzz import fuzz
from matching import sound

ROOT=Path(__file__).resolve().parent

def execute(tmp, data, callback, script='voice_engine.py'):
    exe=ROOT/'voice/python.exe'
    result={}
    with subprocess.Popen([str(exe),'-B','-X','utf8','-u',str(ROOT/script)],cwd=tmp,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=0x08000000) as proc:
        try:
            proc.stdin.write((json.dumps(data)+'\n').encode());proc.stdin.close()
            for line in proc.stdout:
                msg=json.loads(line);result.update(msg)
                if 'fraction' in msg:callback(msg['fraction'],msg.get('label','Reading recording'))
                if msg.get('error'):raise ValueError(msg['error'])
            details=proc.stderr.read().decode('utf8','replace')
            if proc.wait()!=0:raise ValueError(details[-240:] or 'Speech engine failed. Keep the extracted folder together.')
        finally:
            if proc.poll() is None:proc.kill()
    return result

def audio_input(source,tmp,progress):
    from aup import analysis_track
    info=execute(tmp,dict(task='decode',source=str(source)),lambda v,m:progress(v*.73))
    channels=info['channels']
    n=(tmp/'track.raw').stat().st_size//(4*channels)
    if n<1024:raise ValueError('Audio file contains no usable samples.')
    return analysis_track(np.memmap(tmp/'track.raw','<f4','r',shape=(n,channels)),info['rate'],tmp,progress)

def recognize(tmp,config,segments,callback):
    packet=dict(task='asr',recognizer=config.get('recognizer','small'),segments=segments,hints=config.get('hints',''),
        cuda=config.get('cuda',False),speed=config.get('speed','balanced'),
        batchSize=config.get('batchSize',0),reuse=config.get('reuse',True))
    result=execute(tmp,packet,callback)
    return json.loads((tmp/'words.json').read_text('utf8')),result.get('notice','')

def tara_check(tmp,config,segments,rows,keep,matches,ev,callback):
    need=set()
    for i,(a,b) in enumerate(segments):
        j,dist=matches[i]
        confidence=np.mean([w.get('conf',.7) for w in rows[i]]) if rows[i] else 0.
        if (not keep[i] or confidence<.77 or (config.get('script') and len(ev[i])<2) or (j>i and dist<.39)):
            need.add(i)
            if j>i and dist<.41:need.add(int(j))
            if i+1<len(rows):need.add(i+1)
    if not need:return {}
    execute(tmp,dict(checks=[[i,*segments[i]] for i in sorted(need)],cuda=config.get('cuda',False)),callback,'tara.py')
    return {int(i):line for i,line in json.loads((tmp/'tara.json').read_text('utf8')).items()}

def phonetic(text):
    return ''.join(sound(x) for x in text.split())

def guard(segments,rows,keep,ev,script,prior,matches,second):
    # A weak transcript alone must never discard a take.
    raw=[(' '.join(w['word'] for w in r)).strip() for r in rows]
    norm=[phonetic(t) for t in raw]
    words=re.findall(r'[a-zA-Z0-9\u0900-\u097f]+',script)
    entries=[]
    for i,(a,b) in enumerate(segments):
        text=norm[i];n=len(rows[i]);hit=len(ev[i])
        j,dist=matches[i]
        best=0;target=-1
        for k in range(i+1,min(len(rows),i+11)):
            candidate=norm[k]
            if not candidate or not text or len(candidate)<.78*len(text):continue
            ratio=max(fuzz.ratio(text,candidate),fuzz.ratio(text,candidate[:len(text)]))
            if ratio>best:best=ratio;target=k
        acoustic=j>i and dist<.32
        pair=target if best>=81 else int(j) if acoustic else -1
        strong=best>=88 and len(text)>=7 and n>=2
        disagreement=False
        if i in second and pair in second and second[i] and second[pair]:
            left=phonetic(second[i]);right=phonetic(second[pair])
            agree=fuzz.ratio(left,right[:len(left)])
            disagreement=(strong and agree<61) or (not strong and agree>88)
            if agree>86 and acoustic and len(left)>=6:strong=True
        confidence=float(np.mean([w.get('conf',.7) for w in rows[i]])) if n else 0.
        uncertain=False
        later=pair>i and keep[pair] and len(rows[pair])>=max(1,n*.72)
        if not script:
            if not keep[i] and n and not (strong or acoustic):keep[i]=True;uncertain=True
        elif hit>=2 or (hit and n<=3):
            if not keep[i]:uncertain=True
            keep[i]=True
        elif strong and later and not hit and (acoustic or best>=95) and n>=3:
            keep[i]=False
        elif not keep[i] and n and not ((strong or acoustic) and later):
            keep[i]=True;uncertain=True
        if disagreement or (n and confidence<.48 and not acoustic):
            keep[i]=True;uncertain=True
        if not n and b-a>1.2:keep[i]=True;uncertain=True
        if not n and b-a<=1.2 and prior[i]<.56:keep[i]=False
        if hit:
            ids=[v[1] for v in ev[i]]
            expected=' '.join(words[max(0,min(ids)-1):max(ids)+2])
        else:expected=''
        reason=('Check wording' if uncertain else 'Likely retake' if not keep[i] and pair>=0
            else 'Possible noise' if not n else 'Check repeat' if strong and later else 'Script match' if hit else 'Speech')
        uncertain=uncertain or bool(strong and later and keep[i]) or not n or (bool(script) and not hit and n>2)
        entries.append(dict(i=i,a=round(a,3),b=round(b,3),keep=bool(keep[i]),review=bool(uncertain),
            reason=reason,partner=int(pair),text=raw[i],expected=expected,second=second.get(i,''),matched=hit))
        if not keep[i]:entries[-1]['review']=True
    return entries

def script_restarts(script, segments, rows, keep, ev, matches, prior, feats, entries):
    """Resolve chains of false starts against one later complete reading."""
    tokens=[[sound(w['word']) for w in row] for row in rows]
    text=[''.join(t) for t in tokens]
    written=phonetic(script)
    def remove(i,j,reason):
        keep[i]=False
        entries[i].update(keep=False,review=True,reason=reason,partner=j)
    for i in range(len(rows)-1,-1,-1):
        if not rows[i] and feats[i,2]<-16 and prior[i]<.25:
            remove(i,-1,'Low-level noise')
            continue
        j,d=matches[i]
        j=int(j)
        if not (i<j<=i+5 and d<.325 and prior[i]<.46 and len(text[i])>=4):
            continue
        # Resolve a chain A -> B -> C only when its final take survives.
        target=j
        while not keep[target] and target<min(len(rows)-1,i+6):
            nxt,dist=matches[target]
            if not target<nxt<=i+6 or dist>.33:break
            target=int(nxt)
        if not keep[target] or not text[target]:continue
        duration=lambda k:segments[k][1]-segments[k][0]
        if duration(target)<duration(i)*.88 or prior[target]<.5:continue
        lead=text[i]
        if len(lead)>=4 and lead*2 in written:continue
        # A script can intentionally repeat a line. Protect separate written occurrences.
        if len(ev[i])>=2 and len(ev[target])>=2:
            if written.count(lead)>=2:continue
            if len(ev[i])>=.7*len(rows[i]) and len(ev[target])>=.7*len(rows[target]):
                if fuzz.ratio(lead,text[target][:len(lead)])<65:continue
        common=set(tokens[i]) & (set(tokens[j])|set(tokens[target]))
        shared=sum(len(t) for t in common)
        prefix=fuzz.ratio(lead,text[target][:len(lead)])
        if (shared>=5 and (d<.285 or target>j or prefix>=78)) or (
                d<.26 and prior[i]<.1 and not ev[i] and prefix>=70):
            remove(i,target,'Earlier attempt')
    # A restart can replay two or three separate breath groups in one take.
    for j in range(2,len(rows)):
        if not keep[j] or len(ev[j])<3:continue
        for i in range(max(0,j-3),j-1):
            if keep[i] or not text[i] or matches[i][0]!=j or matches[i][1]>.34:continue
            span=''.join(text[i:j])
            if not span or len(span)>len(text[j])*1.08 or span*2 in written:continue
            if fuzz.ratio(span,text[j][:len(span)])<87:continue
            for k in range(i+1,j):
                if len(text[k])>=5 and not ev[k] and text[k] in text[j]:
                    remove(k,j,'Restarted phrase')


def guided_edges(x,segments,rows,ev,keep,partial,script):
    """Trim a repeated tail only when the following take covers it."""
    written=phonetic(script)
    indices=np.flatnonzero(keep).tolist()
    for i,j in zip(indices,indices[1:]):
        if i in partial or not rows[j] or len(rows[i])<3:continue
        a,b=segments[i]
        left=[sound(w['word']) for w in rows[i]]
        right=[sound(w['word']) for w in rows[j]]
        if len(ev[i])<2 or len(ev[j])<2:continue
        if len(set(left))<len(left)*.5:continue
        for count in range(min(len(left)-2,len(right)+1,12),0,-1):
            tail=left[-count:]
            key=''.join(tail)
            if len(key)<3 or key*2 in written:continue
            if count==1:
                # One short overlapping word needs a discarded middle attempt
                # plus evidence that the later take continues the script.
                if j==i+1 or right[0]!=key or len(right)<3:continue
                if not any(matches_text(rows[k],right) for k in range(i+1,j)):continue
            else:
                if len(key)<6 or tail[:2]!=right[:2]:continue
                score=max(fuzz.ratio(key,''.join(right[:n])) for n in range(max(2,count-1),count+2))
                matched=[w for w,_,_ in ev[i] if w>=len(left)-count]
                # A common sentence ending may align to the false start. Only
                # transfer it if the same word also ends the retained prefix.
                if score<80 or (matched and not (
                    matched==[len(left)-1] and left[-count-1]==left[-1]
                    and len(left[-1])<=3 and count>=4)):continue
            w=rows[i][-count]
            t=a+w['start']
            if t<a+.45:continue
            # Search near the estimated word boundary, not at a distant pause.
            radius=.095 if count==1 else .20
            lo=round((t-radius)*16000)
            hi=min(len(x),round((t+radius)*16000))
            y=x[lo:hi];n=len(y)//128
            if not n:continue
            power=10*np.log10(1e-12+np.mean(y[:128*n].reshape(n,128)**2,axis=1))
            times=(lo+np.arange(n)*128+64)/16000
            level=10*np.log10(1e-12+np.mean(x[round(a*16000):round(b*16000)]**2))
            if count==1:
                # Prefer a dip at the first syllable boundary over deeper
                # silence inside the following consonant.
                early=np.flatnonzero((times>=t-.125)&(power<level-6))
                pos=int(early[0]) if len(early) else int(power.argmin())
            else:
                pos=np.argmin(power+110*np.abs(times-t))
            if power[pos]>level-6:continue
            partial[i]=(a,float(times[pos]))
            break


def matches_text(row,right):
    previous=''.join(sound(w['word']) for w in row)
    return len(previous)>=4 and fuzz.partial_ratio(previous,''.join(right))>=72


def trim_end_clicks(x,cuts):
    """Stop before isolated high-amplitude clicks in an otherwise quiet tail."""
    out=[]
    for i,a,b,pad in cuts:
        lo=max(round(a*16000),round(b*16000)-2560)
        tail=x[lo:round(b*16000)]
        if len(tail)>=1920:
            y=np.abs(tail)
            k=int(np.argmax(y))
            if 640<=k<len(y)-560 and y[k]>.25:
                quiet=max(y[k-608:k-160].max(),y[k+160:k+560].max())
                if quiet<y[k]*.065 and np.count_nonzero(y[k-160:k+160]>y[k]*.25)<100:
                    b=(lo+k-160)/16000
        out.append((i,a,b,pad))
    return out


def review(tmp,entries,keep,partial,send):
    send(review=entries)
    while not (tmp/'decisions.json').exists():
        if (tmp/'cancel').exists():raise InterruptedError('Cancelled')
        time.sleep(.14)
    choices=json.loads((tmp/'decisions.json').read_text('utf8'))
    if len(choices)!=len(keep) or not all(type(v)==bool for v in choices):raise ValueError('Invalid take selection.')
    for i,k in enumerate(choices):
        if not k or not keep[i]:partial.pop(i,None)
        keep[i]=k

def repeated(cuts,rows,ev,segments,x,script):
    # Cut a repeated run only with text agreement, a later copy and a quiet boundary.
    output=[];written=phonetic(script)
    for i,a,b,pad in cuts:
        line=rows[i];tokens=[sound(w['word']) for w in line];removed=[]
        if script and len(tokens)>=6 and len(set(tokens))<.55*len(tokens):
            output.append((i,a,b,pad))
            continue
        for j in range(len(line)):
            for count in range(min(8,(len(line)-j)//2),0,-1):
                after=j+count
                if tokens[j:after]!=tokens[after:after+count]:continue
                key=''.join(tokens[j:after])
                if len(key)<4 or (written and key*2 in written):continue
                if count==1 and (not script or key not in written or len(key)<5):continue
                if any(j<=w<after for w,k,q in ev[i]):continue
                if min(w.get('conf',.8) for w in line[j:after+count])<.63:continue
                off=segments[i][0]
                start=off+line[j]['start'];end=off+line[after]['start']
                if start<a-.04 or end>=b-.06 or end-start<.18:continue
                if removed and start<removed[-1][1]+.08:continue
                def quiet(t):
                    lo=max(0,round((t-.06)*16000));hi=min(len(x),round((t+.04)*16000))
                    y=x[lo:hi];m=len(y)//128
                    if not m:return t,1.
                    v=np.mean(y[:128*m].reshape(m,128)**2,axis=1)
                    return (lo+int(v.argmin())*128+64)/16000,float(v.min())
                l,e1=quiet(start);r,e2=quiet(end)
                if e1>.00026 or e2>.00026 or r-l<.12:continue
                removed.append((max(a,l),min(b,r)));break
        for left,right in removed:
            if left-a>.065:output.append((i,a,left,.025))
            a=right
        if b-a>.045:output.append((i,a,b,pad))
    return output

def denoise(z,rate,status):
    # Mild, channel-linked spectral floor attenuation. No gain above unity.
    n=2**round(np.log2(rate*.035));step=n//2
    w=np.sqrt(np.hanning(n+1)[:-1]).astype('f')[:,None]
    candidates=np.linspace(0,max(0,len(z)-n),min(900,max(1,len(z)//n)),dtype=int)
    if len(candidates)<6:return
    spectra=np.array([np.abs(np.fft.rfft(z[j:j+n]*w,axis=0)).mean(1) for j in candidates])
    noise=np.percentile(spectra,10,axis=0)
    prev=np.zeros((step,z.shape[1]),'f');smooth=np.ones_like(noise)
    for i in range(-step,len(z),step):
        frame=np.zeros_like(w).repeat(z.shape[1],axis=1)
        l=max(0,i);r=min(len(z),i+n)
        frame[l-i:r-i]=z[l:r]
        f=np.fft.rfft(frame*w,axis=0)
        g=np.clip(1.-.95*noise/(np.abs(f).mean(1)+1e-7),.48,1.)
        smooth=.45*smooth+.55*g
        out=np.fft.irfft(f*smooth[:,None],axis=0)*w
        if i>=0:
            m=min(step,len(z)-i);z[i:i+m]=prev[:m]+out[:m]
        prev=out[step:]
        if i%(step*1200)==0:status(88,'Reducing steady background noise')
    z.flush()
