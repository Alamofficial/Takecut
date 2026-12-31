"""Run the independent audio decoder and recognizer on 16 kHz mono narration."""
import json, sys, os, pathlib, time
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2')
import numpy as np
root=Path(__file__).resolve().parent
tmp=Path.cwd()
def status(**kw):
    if (tmp/'cancel').exists():raise InterruptedError('Cancelled')
    print(json.dumps(kw),flush=True)

def decode(source):
    import av
    with av.open(source,options={'protocol_whitelist':'file,pipe'}) as stream:
        track=stream.streams.audio[0]
        rate=int(track.rate or 48000)
        if not 8000<=rate<=192000:raise ValueError('Unsupported audio rate.')
        channels=1 if track.channels==1 else 2
        resampler=av.AudioResampler(format='flt',layout='mono' if channels==1 else 'stereo',rate=rate)
        with (tmp/'track.raw').open('wb') as out:
            for i,frame in enumerate(stream.decode(track)):
                for f in resampler.resample(frame):out.write(f.to_ndarray().astype('<f4',copy=False).tobytes())
                if i%500==0:status(fraction=min(.98,(frame.time or 0)/max(1,(stream.duration or 0)/1e6)))
            for f in resampler.resample(None):out.write(f.to_ndarray().astype('<f4',copy=False).tobytes())
    status(rate=rate,channels=channels)

def recognize(cfg):
    sys.path.insert(0, str(root))
    from speech_batches import run
    x=np.memmap('analysis.raw',dtype='<f4',mode='r')
    kind=cfg.get('recognizer','large')
    if kind=='custom':
        path=Path(os.environ['LOCALAPPDATA'])/'TakeCut'/'models'/'large-v3'
        if not (path/'model.bin').is_file():
            raise ValueError('Choose the bundled Whisper Large v3 Turbo or add a CTranslate2 model in the custom folder.')
    elif kind in ('small','quick'):
        path=root/'voice'/'small'
    else:
        path=root/'voice'/'turbo'
        if not all((path/n).is_file() for n in ('model.bin','config.json','tokenizer.json','preprocessor_config.json','vocabulary.json')):
            raise ValueError('Missing Turbo files. Extract the complete Windows ZIP or choose Whisper Small.')
    cpu=max(1,min(6,(os.cpu_count() or 4)//2))
    def load(device):
        from faster_whisper import WhisperModel
        return WhisperModel(str(path),device=device,local_files_only=True,compute_type='int8' if device=='cpu' else 'float16',cpu_threads=cpu,num_workers=1)
    rows=run(cfg,x,path,load,status)
    (tmp/'words.json').write_text(json.dumps(rows,ensure_ascii=False),'utf8')
    status(fraction=1)

try:
    task=json.loads(sys.stdin.buffer.readline().decode())
    if task['task']=='decode':decode(task['source'])
    else:recognize(task)
except Exception as e:
    print(json.dumps({'error':str(e)[:340] or type(e).__name__}),flush=True)
    sys.exit(1)
