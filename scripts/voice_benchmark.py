"""Local VoxCPM2 GGUF reference-voice benchmark; no network calls."""
import argparse, json, subprocess, time, wave, hashlib, os
from pathlib import Path
import psutil

def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''): h.update(b)
    return h.hexdigest()

def measure(cmd, output, log, timeout=900, ram_limit=11*1024**3):
    output=Path(output); log=Path(log)
    if output.exists(): raise FileExistsError(output)
    start=time.monotonic(); peak=0
    with log.open('wb') as f:
        proc=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
        try:
            parent=psutil.Process(proc.pid)
            while proc.poll() is None:
                rss=0
                for p in [parent]+parent.children(recursive=True):
                    try: rss+=p.memory_info().rss
                    except psutil.NoSuchProcess: pass
                peak=max(peak,rss)
                if rss>ram_limit or time.monotonic()-start>timeout:
                    raise RuntimeError('RAM or time safety limit reached')
                time.sleep(.1)
            if proc.returncode: raise RuntimeError(f'Engine exited {proc.returncode}; see {log.name}')
            with wave.open(str(output),'rb') as w:
                duration=w.getnframes()/w.getframerate()
                if duration<.2: raise ValueError('Audio too short')
                sample_rate=w.getframerate()
            elapsed=time.monotonic()-start
            return {'seconds':round(duration,3),'elapsed_seconds':round(elapsed,3),'rtf':round(elapsed/duration,3),'peak_sampled_process_tree_rss_mib':round(peak/1048576,1),'sample_rate':sample_rate,'sha256':digest(output),'listening_qa':'required'}
        except BaseException:
            try: children=psutil.Process(proc.pid).children(recursive=True)
            except psutil.NoSuchProcess: children=[]
            for child in children:
                try: child.kill()
                except psutil.NoSuchProcess: pass
            if proc.poll() is None: proc.kill()
            proc.wait(); raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ['cli','base','acoustic','reference','text','out']: p.add_argument('--'+arg,type=Path,required=True)
    p.add_argument('--transcript',type=Path); p.add_argument('--timeout',type=int,default=900)
    a=p.parse_args()
    for path in [a.cli,a.base,a.acoustic,a.reference,a.text]+([a.transcript] if a.transcript else []):
        if not path.is_file(): p.error(f'Missing file: {path}')
    a.out.mkdir(parents=True,exist_ok=True); out=a.out/'clone.wav'; log=a.out/'engine.log'; report=a.out/'benchmark.json'
    if any(x.exists() for x in (out,log,report)): p.error('Choose a new output folder; existing evidence is protected')
    text=a.text.read_text(encoding='utf-8-sig').strip()
    if not text or len(text)>500: p.error('Use a short nonempty test passage (max 500 characters)')
    cmd=[str(a.cli.resolve()),'-t',text,'-r',str(a.reference.resolve()),'-o',str(out.resolve())]
    if a.transcript: cmd+=['--prompt-wav',str(a.reference.resolve()),'--prompt-text',a.transcript.read_text(encoding='utf-8-sig').strip()]
    cmd += [str(a.base.resolve()),str(a.acoustic.resolve())]
    try: result=measure(cmd,out,log,a.timeout); result['status']='generated_not_listening_approved'
    except Exception as e: result={'status':'failed','error':str(e)}
    result['reference_sha256']=digest(a.reference)
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(result,indent=2))
    return 0 if result['status'].startswith('generated') else 1

if __name__=='__main__': raise SystemExit(main())
