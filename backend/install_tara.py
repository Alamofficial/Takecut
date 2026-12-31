"""Optional, user-triggered per-user installation. No source audio is opened."""
from pathlib import Path
import urllib.request,sys,json,os,hashlib,tempfile,shutil
target=Path(os.environ['LOCALAPPDATA'])/'TakeCut'/'tara'
target.mkdir(parents=True,exist_ok=True)
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
def step(s):print(s,flush=True)
def install():
    if shutil.disk_usage(target).free < 10*1024**3:raise ValueError('Free at least 10 GB for installation.')
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        step('Downloading the Python installer from PyPI')
        with urllib.request.urlopen('https://pypi.org/pypi/pip/25.3/json',timeout=40) as res:meta=json.load(res)
        whl=next(o for o in meta['urls'] if o['filename'].endswith('py3-none-any.whl'))
        file=Path(tmp)/whl['filename']
        urllib.request.urlretrieve(whl['url'],file)
        if hashlib.sha256(file.read_bytes()).hexdigest()!=whl['digests']['sha256']:raise ValueError('Installer verification failed.')
        sys.path.insert(0,str(file))
        from pip._internal.cli.main import main
        step('Installing the local inference runtime')
        if main(['--isolated','install','-q','--disable-pip-version-check','--no-cache-dir','--only-binary=:all:','--upgrade','--target',str(target/'libs'),'torch==2.9.1','transformers==4.57.3','numpy==2.2.6','safetensors']):raise ValueError('Installation failed. Check internet and free space.')
        sys.path.insert(0,str(target/'libs'))
        step('Downloading Tara from Hugging Face · 3.09 GB')
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id='Trelis/tara',local_dir=str(target/'model'),allow_patterns=['*.safetensors','*.json','*.txt','LICENSE*','README.md'])
        if not (target/'model/model.safetensors').exists():raise ValueError('Model download incomplete.')
        (target/'ready').write_text('Trelis/tara')
        step('Tara installed')
try:install()
except Exception as e:
    step('Could not install Tara. '+str(e)[:170])
    sys.exit(1)
