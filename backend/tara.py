"""Optional local Trelis/Tara speech cross-check. Only returns text, never synthetic word times."""
import sys,os,json
from pathlib import Path
os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
def main():
    sys.path.insert(0,str(Path(os.environ['LOCALAPPDATA'])/'TakeCut'/'tara'/'libs'))
    import numpy as np,torch
    from transformers import WhisperProcessor, WhisperForConditionalGeneration
    job=json.loads(sys.stdin.buffer.readline().decode())
    base=Path(os.environ['LOCALAPPDATA'])/'TakeCut'/'tara'
    place='cuda' if job.get('cuda') and torch.cuda.is_available() else 'cpu'
    dtype=torch.bfloat16 if place=='cuda' and torch.cuda.is_bf16_supported() else torch.float16 if place=='cuda' else torch.float32
    proc=WhisperProcessor.from_pretrained(base/'model',local_files_only=True)
    model=WhisperForConditionalGeneration.from_pretrained(base/'model',torch_dtype=dtype,local_files_only=True,use_safetensors=True).to(place).eval()
    tok=proc.tokenizer
    tags=['<|startoftranscript|>','<|hi|>','<|mixedcode|>','<|transcribe|>','<|notimestamps|>']
    prefix=torch.tensor([[tok.convert_tokens_to_ids(s) for s in tags]],device=place)
    x=np.memmap('analysis.raw',dtype='<f4',mode='r')
    results={}
    tasks=job['checks']
    for n,(idx,a,b) in enumerate(tasks):
        if Path('cancel').exists():raise InterruptedError('Cancelled')
        if b-a>29:continue
        print(json.dumps(dict(fraction=n/len(tasks),label=f'Tara · checking uncertain take {n+1}/{len(tasks)}')),flush=True)
        f=proc(np.asarray(x[round(a*16000):round(b*16000)]),sampling_rate=16000,return_tensors='pt').input_features.to(place,dtype)
        with torch.inference_mode():
            enc=model.model.encoder(f)
            out=prefix
            cache=None
            for _ in range(min(400,int((b-a)*15)+16)):
                resp=model(encoder_outputs=enc,decoder_input_ids=out if cache is None else out[:,-1:],past_key_values=cache,use_cache=True)
                cache=resp.past_key_values
                token=resp.logits[:,-1].argmax(dim=-1,keepdim=True)
                if token.item()==tok.eos_token_id:break
                out=torch.cat((out,token),1)
        results[idx]=tok.decode(out[0,5:],skip_special_tokens=True).strip()
    Path('tara.json').write_text(json.dumps(results,ensure_ascii=False),'utf8')
try:main()
except Exception as e:
    print(json.dumps(dict(error=str(e)[:320])),flush=True)
    sys.exit(1)
