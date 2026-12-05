from __future__ import annotations
import argparse, hashlib, json, math, os, shutil, subprocess, sys, tempfile, wave, array
from pathlib import Path
from fractions import Fraction

import candle_layers

VERSION = '0.4.5'
DEFAULTS = dict(duration=1800, outro=15, width=1920, height=1080, fps=30,
                transition=11, phase_cuts=[595,1190], candle_width=0.32,
                candle_x=0.5, candle_y=0.8, zoom=1.11, peak=0.5,
                blend='screen', glow=0.14, encoder='auto', nature_volume=0.28,
                fire_volume=0.18, heartbeat_volume=0.18, protocol='01',
                rune='', botanicals='', wb_article='', heartbeat_auto=False,
                profile='protocol', candle_composite='legacy', dna_pulse=False)
VIDEO_EXT={'.mp4','.mov','.mkv','.webm','.avi','.m4v'}
AUDIO_EXT={'.wav','.mp3','.flac','.m4a','.aac','.ogg','.opus','.mp4'}
IMAGE_EXT={'.png','.jpg','.jpeg','.webp'}


def run(args, capture=False):
    result=subprocess.run([str(a) for a in args], check=True, text=True, encoding='utf-8', errors='replace', stdout=subprocess.PIPE if capture else None, stderr=subprocess.PIPE if capture else None)
    return result


def ff(args, capture=False):
    return run(['ffmpeg','-hide_banner','-nostdin','-y','-filter_complex_threads','2',*args],capture)


def probe(path):
    return json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',path],True).stdout)


def duration(p):
    d=float(p['format'].get('duration',0))
    if not math.isfinite(d) or d<=0: raise ValueError('Invalid input duration')
    return d


def write_json(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def find(folder,stem,exts,required=True):
    matches=sorted(p for p in folder.iterdir() if p.is_file() and p.stem.lower()==stem and p.suffix.lower() in exts)
    if len(matches)>1: raise ValueError(f'Multiple inputs named {stem}: {matches}')
    if not matches and required: raise ValueError(f'Missing input: {stem} in {folder}')
    return matches[0] if matches else None


def validate_config(cfg):
    profile=cfg.get('profile','protocol')
    if profile not in ('protocol','short') or cfg.get('candle_composite','legacy') not in ('legacy','layers','auto'):
        raise ValueError('Неизвестный режим проекта или композитинга.')
    w,h,f=cfg['width'],cfg['height'],cfg['fps']; main=cfg['duration']-cfg['outro']; a,b=cfg['phase_cuts']; t=cfg['transition']
    if not all(isinstance(i,int) and i>0 for i in (w,h,f)) or w%2 or h%2 or w*9!=h*16: raise ValueError('Expected even 16:9 dimensions and integer FPS')
    if cfg['encoder'] not in ('auto','h264_nvenc','libx264'): raise ValueError('Invalid encoder')
    if type(cfg.get('dna_pulse',False)) is not bool:
        raise ValueError('Некорректная настройка пульсации спирали.')
    if profile=='short':
        if not math.isfinite(cfg['duration']) or cfg['duration']<0 or cfg['outro']!=0:
            raise ValueError('Для короткого проекта задайте длительность от 0 и финал 0 с.')
        return
    if not (0<t<a and a+t<b and b+t<main and cfg['outro']>0): raise ValueError('Invalid phase cuts or durations')
    if not (0<cfg['candle_width']<=1 and 0<=cfg['candle_x']<=1 and 0<=cfg['candle_y']<=1 and 0<cfg['peak']<1 and 1<=cfg['zoom']<=1.12 and cfg['blend'] in ('screen','lighten')): raise ValueError('Invalid composition settings')
    for k in ('glow','nature_volume','fire_volume','heartbeat_volume'):
        if not (0<=cfg[k]<=1): raise ValueError(f'Invalid {k}: expected 0..1')
    if type(cfg.get('heartbeat_auto')) is not bool: raise ValueError('Invalid heartbeat_auto')
    if not all(math.isfinite(float(cfg[k])) for k in ('duration','outro','transition','peak','zoom','candle_width','candle_x','candle_y')): raise ValueError('Invalid numeric configuration')


def load(project):
    project=project.resolve(); src=project/'input'; cfg=DEFAULTS|json.loads((project/'project.json').read_text(encoding='utf-8-sig'))
    validate_config(cfg)
    if cfg['profile']=='short':
        files={'bg_1':find(src,'bg_1',VIDEO_EXT|IMAGE_EXT), 'music_1':find(src,'music_1',AUDIO_EXT)}
        spiral=find(src,'dna_spiral',VIDEO_EXT|IMAGE_EXT,False)
        if spiral:
            files['dna_spiral']=spiral
        elif cfg['dna_pulse']:
            raise ValueError('Добавьте PNG или видео спирали для пульсации.')
        return project,cfg,files
    files={k:find(src,k,VIDEO_EXT) for k in ['candle','bg_1','bg_2','bg_3']}
    files|={k:find(src,k,AUDIO_EXT,k.startswith('music')) for k in ['music_1','music_2','music_3','nature_1','nature_2','nature_3','fire','heartbeat']}
    files['logo_herb']=find(src,'logo_herb',{'.png'})
    if cfg['candle_composite']=='layers':
        body=find(src,'candle_body',VIDEO_EXT|{'.png'},False)
        flame=find(src,'candle_flame',VIDEO_EXT,False)
        if body and flame:
            files.update(candle_body=body,candle_flame=flame,
                         candle_glow=find(src,'candle_glow',VIDEO_EXT|{'.png'},False))
    for group in [('nature_1','nature_2','nature_3')]:
        if any(files[k] for k in group) and not all(files[k] for k in group): raise ValueError('Provide all 3 nature tracks or none')
    return project,cfg,files


def fingerprint(cfg,files):
    settings=cfg.copy()
    if settings.get('dna_pulse') is False:
        settings.pop('dna_pulse',None)
    if settings.get('profile')=='protocol' and settings.get('candle_composite')=='legacy':
        settings.pop('profile',None)
        settings.pop('candle_composite',None)
    obj={'config':settings,'version':'0.3.0','files':{k:[str(p.name),p.stat().st_size,p.stat().st_mtime_ns] for k,p in files.items() if p}}
    if automatic_masks(cfg,files):
        from auto_mattes import REVISION, MODEL_SHA256
        obj['automatic_mattes']=[REVISION,MODEL_SHA256]
    elif files.get('candle_body'):
        obj['lighting']=1
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()


def analyze(project,cfg,files):
    result={}
    for k,p in files.items():
        if p is None: continue
        info=probe(p); kind='video' if k.startswith('bg_') or k in ('candle','logo_herb','dna_spiral',*candle_layers.ROLES) else 'audio'
        stream=next((s for s in info['streams'] if s['codec_type']==kind),None)
        if stream is None: raise ValueError(f'{p.name}: no {kind} stream')
        result[k]={'file':p.name,'duration':None if p.suffix.lower() in IMAGE_EXT else duration(info),'stream':stream}
        if kind=='audio':
            stats=ff(['-i',p,'-vn','-af','ebur128=peak=true','-f','null','-'],True).stderr
            result[k]['loudness_summary']=stats.rsplit('Summary:',1)[-1].strip()
    if files.get('candle_body'):
        candle_layers.validate(result)
    out=project/'output';out.mkdir(exist_ok=True);write_json(out/'analysis.json',result)
    return result


def encoder(name):
    if name not in ('auto','h264_nvenc','libx264'): raise ValueError('Unknown encoder')
    if name=='libx264': return name
    try:
        ff(['-f','lavfi','-i','color=s=256x144:r=30','-frames:v','2','-c:v','h264_nvenc','-f','null','-'],True)
        return 'h264_nvenc'
    except subprocess.CalledProcessError:
        if name!='auto': raise
        return 'libx264'


def enc_args(name):
    return ['-c:v',name,'-preset','p5','-rc','vbr','-cq','19','-b:v','0'] if name=='h264_nvenc' else ['-c:v','libx264','-preset','veryfast','-crf','19','-threads','4']


def norm(w,h,f):
    return f'fps={f},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=yuv420p,settb=AVTB'


def geom(cfg,info):
    w,h=cfg['width'],cfg['height']; s=info['candle']['stream']; sw,sh=s['width'],s['height']; cw=min(int(w*cfg['candle_width'])//2*2,int(h*sw/sh)//2*2); ch=round(cw*sh/sw/2)*2
    if cw<2 or ch<2: raise ValueError('Invalid candle size')
    x=max(0,min(w-cw,round(w*cfg['candle_x']-cw/2))); y=max(0,min(h-ch,round(h*cfg['candle_y']-ch)))
    return cw,ch,x,y


def glow_image(path,cfg,info):
    w,h=cfg['width'],cfg['height']; cw,ch,x,y=geom(cfg,info); px=(x+cw/2)/w; py=(y+ch)/h; amp=cfg['glow']; data=bytearray()
    for j in range(90):
        for i in range(160):
            v=amp*math.exp(-0.5*((i/160-px)**2/.095**2+(j/90-py)**2/.027**2)); data.extend(int(max(0,min(255,v*k))) for k in (255,139,48))
    path.write_bytes(b'P6\n160 90\n255\n'+data)


def compose(cfg,info,bg,candle,glow,zoom_expr,retime=1,masks=None,preroll=0):
    w,h,f=cfg['width'],cfg['height'],cfg['fps']; cw,ch,x,y=geom(cfg,info)
    base=(f'[{bg}]format=gbrp[bgrgb];[{glow}]scale={w}:{h},format=gbrp[gl];'
          f'[bgrgb][gl]blend=all_mode=screen:shortest=1[lit];')
    if masks:
        layers=candle_layers.graph(candle,masks,(w,h),(cw,ch,x,y),f,retime,preroll,'lit')
    else:
        layers=(f'[{candle}]setpts=(PTS-STARTPTS)*{retime:.12f},fps={f},scale={cw}:{ch},setsar=1,format=gbrp,pad={w}:{h}:{x}:{y}:black[fg];'
                f'[lit][fg]blend=all_mode={cfg["blend"]}:shortest=1,format=yuv420p')
    return base+layers+f",zoompan=z='{zoom_expr}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={w}x{h}:fps={f},setsar=1,format=yuv420p"


def zoom_at(cfg,p):
    return 1+(cfg['zoom']-1)*(0.5-0.5*math.cos(math.pi*min(p/cfg['peak'],(1-p)/(1-cfg['peak']))))


def pingpong(src,dest,cfg):
    # Limit reverse buffering to a 12-second source window, keeping RAM bounded.
    f=cfg['fps'];w,h=cfg['width'],cfg['height'];d=min(duration(probe(src)),12, 768_000_000/(w*h*1.5*f)); n=max(3,math.floor(d*f));
    graph=f'[0:v]{norm(w,h,f)},trim=end_frame={n},setpts=PTS-STARTPTS,split[a][b];[b]reverse,trim=start_frame=1:end_frame={max(2,n-1)},setpts=PTS-STARTPTS[r];[a][r]concat=n=2:v=1:a=0[v]'
    ff(['-i',src,'-filter_complex',graph,'-map','[v]','-an','-c:v','libx264','-threads','4','-preset','ultrafast','-crf','17',dest])


def automatic_masks(cfg, files):
    return cfg.get('profile') != 'short' and cfg.get('candle_composite') in ('auto', 'layers') and not files.get('candle_body')


def resolve_masks(project, cfg, files, info):
    if not automatic_masks(cfg, files):
        return files, info
    from auto_mattes import video_mattes
    generated = video_mattes(files['candle'], info['candle'], project / 'output' / '.automatic-mattes')
    media = {role: {'duration': duration(probe(path))} for role, path in generated.items()}
    return files | generated, info | media


def preview(project,cfg,files,info):
    if cfg.get('profile')=='short':
        return preview_short(project,cfg,files,info)
    out=project/'output'; (out/'approved.json').unlink(missing_ok=True); (out/'preview.json').unlink(missing_ok=True); main=cfg['duration']-cfg['outro']; a,b=cfg['phase_cuts']; t=cfg['transition']; f=cfg['fps']; w,h=cfg['width'],cfg['height'];
    times=[min(a/2,main*.05),(a+t+b)/2,(b+t+main)/2]
    stamp=fingerprint(cfg,files)
    files,info=resolve_masks(project,cfg,files,info)
    with tempfile.TemporaryDirectory(dir=project) as temp:
        temp=Path(temp); glow=temp/'glow.ppm';glow_image(glow,cfg,info)
        for i,(name,when) in enumerate(zip(('start','peak','end'),times),1):
            loop=temp/f'bg{i}.mp4';pingpong(files[f'bg_{i}'],loop,cfg); local=when-[0,a,b][i-1]; offset=local%duration(probe(loop)); ctime=min(info['candle']['duration']-1/f,when/main*info['candle']['duration']); ctime=max(0,ctime)
            preroll=min(ctime, float(2 / candle_layers.rate(info['candle']['stream']))) if files.get('candle_body') else 0
            seek=ctime-preroll
            masks,labels=candle_layers.inputs(files,info,3,seek)
            graph=f'[0:v]{norm(w,h,f)},setpts=PTS-STARTPTS[bg];'+compose(cfg,info,'bg','1:v','2:v',str(zoom_at(cfg,when/main)),masks=labels,preroll=preroll)+'[v]'
            ff(['-stream_loop','-1','-ss',offset,'-i',loop,'-ss',seek,'-i',files['candle'],'-loop','1','-framerate',f,'-i',glow,*masks,'-filter_complex',graph,'-map','[v]','-frames:v','1','-q:v','2',out/f'preview_{name}.jpg'])
            ff(['-i',out/f'preview_{name}.jpg','-vf','scale=280:-1','-frames:v','1','-threads','1',out/f'preview_{name}.png'])
    write_json(out/'preview.json',{'fingerprint':stamp,'times':times})
    (out/'approved.json').unlink(missing_ok=True)


def short_duration(cfg, info):
    requested = cfg['duration']
    fps = cfg['fps']
    frames = round(requested * fps) if requested else math.floor(info['music_1']['duration'] * fps + 1e-6)
    if frames < 1:
        raise ValueError('Трек короче одного кадра.')
    return frames / fps


def short_background(path, info, fps, time=0):
    if info['duration'] is None:
        return ['-f','image2','-loop','1','-framerate',fps,'-i',path]
    return ['-stream_loop','-1','-ss',time % info['duration'],'-i',path]


def short_spiral(cfg, files, info):
    if not files.get('dna_spiral'):
        return None
    from spiral_pulse import Spiral, track_envelope
    envelope=track_envelope(files['music_1']) if cfg['dna_pulse'] else None
    return Spiral(files['dna_spiral'],info['dna_spiral'],(cfg['width'],cfg['height']),cfg['fps'],envelope)


def short_graph(w,h,fps):
    return f'[0:v]{norm(w,h,fps)}[back];[back][1:v]overlay=(W-w)/2:(H-h)/2:shortest=1:format=auto,format=yuv420p[v]'


def preview_short(project, cfg, files, info):
    out = project / 'output'
    (out/'approved.json').unlink(missing_ok=True)
    (out/'preview.json').unlink(missing_ok=True)
    seconds = short_duration(cfg, info)
    w, h, fps = (cfg[key] for key in ('width','height','fps'))
    times = [max(0, min(seconds - 1/fps, seconds * part)) for part in (0.05, 0.5, 0.95)]
    spiral=short_spiral(cfg,files,info)
    with tempfile.TemporaryDirectory(dir=project) as directory:
        layer=Path(directory)/'spiral.png'
        for name, when in zip(('start','peak','end'), times):
            source = short_background(files['bg_1'], info['bg_1'], fps, when)
            frame = out / f'preview_{name}.jpg'
            if spiral:
                spiral.preview(layer,when)
                filters=['-loop','1','-framerate',fps,'-i',layer,'-filter_complex',short_graph(w,h,fps),'-map','[v]']
            else:
                filters=['-vf',norm(w,h,fps)]
            ff([*source,*filters,'-an','-frames:v','1','-q:v','2',frame])
            ff(['-i',frame,'-vf','scale=280:-1','-frames:v','1','-threads','1',out/f'preview_{name}.png'])
    write_json(out/'preview.json',{'fingerprint':fingerprint(cfg,files),'times':times})


def approve(project,cfg,files):
    out=project/'output'; stamp=json.loads((out/'preview.json').read_text(encoding='utf-8'))
    if stamp['fingerprint']!=fingerprint(cfg,files) or not all((out/f'preview_{n}.jpg').is_file() for n in ('start','peak','end')): raise ValueError('Preview missing or stale; generate again')
    write_json(out/'approved.json',stamp)


def synth_heartbeat(dest, seconds):
    # Two softly damped low-frequency pulses per beat, gradually slowing 78 → 49 BPM.
    rate=48000; sample_count=round(seconds*rate); pos=0; next_beat=0.0; beat=-10.0
    # Precompute two thumps at 52 and 43 Hz, with no abrupt sample edges.
    length=int(rate*.45); pulse=array.array('h')
    for j in range(length):
        t=j/rate
        def thump(x,f,d): return math.sin(2*math.pi*f*x)*math.exp(-x/d)*min(1,x/.012) if x>=0 else 0
        pulse.append(round(15000*(thump(t,52,.055)+.65*thump(t-.17,43,.045))))
    with wave.open(str(dest),'wb') as w:
        w.setparams((1,2,rate,0,'NONE','not compressed'))
        while pos<sample_count:
            end=min(sample_count,pos+rate); buf=array.array('h',[0])*(end-pos)
            while next_beat<end:
                beat=round(next_beat); bpm=78-29*min(1,beat/sample_count); next_beat+=rate*60/bpm
                # Beat may extend across the current block; keep previous tails separately below.
                for j in range(max(0,pos-beat),min(length,end-beat)):
                    buf[beat+j-pos]=pulse[j]
            # The prior beat can spill into the next block: recover using stored beat position.
            if pos and prev_beat+length>pos:
                for j in range(pos-prev_beat,min(length,end-prev_beat)):
                    buf[prev_beat+j-pos]=pulse[j]
            prev_beat=beat
            if sys.byteorder!='little': buf.byteswap()
            w.writeframesraw(buf.tobytes());pos=end


def mix_audio(cfg,files,temp):
    main=cfg['duration']-cfg['outro']; total=cfg['duration']; a,b=cfg['phase_cuts'];t=cfg['transition']; lengths=[a+t,b-a+t,main-b]; inputs=[]; graph=[]; labels=[]
    def layer(k,length,vol):
        i=len(inputs)//4; inputs.extend(['-stream_loop','-1','-i',files[k]]); label=f'a{i}'; graph.append(f'[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=duration={length},asetpts=PTS-STARTPTS,volume={vol}[{label}]');return label
    def phases(prefix,vol):
        l=[layer(f'{prefix}_{i+1}',length,vol) for i,length in enumerate(lengths)]; p=prefix+'x'; q=prefix+'y';graph.extend([f'[{l[0]}][{l[1]}]acrossfade=d={t}:c1=tri:c2=tri[{p}]',f'[{p}][{l[2]}]acrossfade=d={t}:c1=tri:c2=tri[{q}]']);return q
    if cfg.get('profile')=='short':
        labels.append(layer('music_1',main,1))
        fade=min(0.25,main/5)
    else:
        labels.append(phases('music',1))
        if files['nature_1']: labels.append(phases('nature',cfg['nature_volume']))
        files=files.copy()
        if cfg.get('heartbeat_auto') and not files['heartbeat']:
            files['heartbeat']=temp/'heartbeat.wav'; synth_heartbeat(files['heartbeat'],main)
        for k in ('fire','heartbeat'):
            if files[k]: labels.append(layer(k,main,cfg[k+'_volume']))
        fade=min(6,main/5)
    graph.append(''.join(f'[{l}]' for l in labels)+f'amix=inputs={len(labels)}:normalize=0:duration=longest,afade=t=out:st={main-fade}:d={fade},apad,atrim=duration={total}[mix]')
    raw=temp/'mix.wav'; ff([*inputs,'-filter_complex',';'.join(graph),'-map','[mix]','-c:a','pcm_f32le',raw]);
    ln='loudnorm=I=-14:TP=-1.5:LRA=11'; stats=ff(['-i',raw,'-af',ln+':print_format=json','-f','null','-'],True).stderr; measured=json.loads(stats[stats.rfind('{'):stats.rfind('}')+1]);
    if not all(math.isfinite(float(measured[k])) for k in ('input_i','input_tp','input_lra','input_thresh','target_offset')): raise ValueError('Audio is silent or loudness measurement failed')
    norm2=ln+':linear=true:'+':'.join(f'{k}={measured[v]}' for k,v in [('measured_I','input_i'),('measured_TP','input_tp'),('measured_LRA','input_lra'),('measured_thresh','input_thresh'),('offset','target_offset')]); mastered=temp/'master.wav'; ff(['-i',raw,'-af',norm2,'-ar','48000','-c:a','pcm_s24le',mastered]); return mastered


def verify_and_save(out, cfg, video, audio, enc):
    w,h,f=cfg['width'],cfg['height'],cfg['fps']
    p=probe(video);v=next(s for s in p['streams'] if s['codec_type']=='video'); actual=duration(p)
    if abs(actual-cfg['duration'])>1/f+.02 or (v['width'],v['height'])!=(w,h) or Fraction(v['avg_frame_rate'])!=f or int(v.get('nb_frames',0))!=round(cfg['duration']*f): raise ValueError(f'Output verification failed: duration {actual}, {v["avg_frame_rate"]}')
    loud=ff(['-i',video,'-vn','-af','loudnorm=I=-14:TP=-1:LRA=11:print_format=json','-f','null','-'],True).stderr; loud=json.loads(loud[loud.rfind('{'):loud.rfind('}')+1]);
    report={'duration':actual,'width':w,'height':h,'fps':f,'encoder':enc,'integrated_lufs':float(loud['input_i']),'true_peak_dbtp':float(loud['input_tp']),'audio_target_pass':abs(float(loud['input_i'])+14)<=1 and float(loud['input_tp'])<=-1}
    write_json(out/'render_report.json',report)
    if not report['audio_target_pass']: raise ValueError('Final audio QC failed; see render_report.json')
    shutil.copy2(audio,out/'master.wav');os.replace(video,out/'final.mp4')


def render_short(project, cfg, files, info, enc):
    out = project / 'output'
    w, h, fps = (cfg[key] for key in ('width','height','fps'))
    with tempfile.TemporaryDirectory(dir=project) as temp:
        temp = Path(temp)
        audio = mix_audio(cfg,files,temp)
        video = temp / 'final.mp4'
        background = short_background(files['bg_1'],info['bg_1'],fps)
        spiral=short_spiral(cfg,files,info)
        if spiral:
            layer=temp/'spiral.mov'
            spiral.animation(layer,cfg['duration'])
            background+=['-i',layer]
            filters=['-filter_complex',short_graph(w,h,fps),'-map','[v]','-map','2:a:0']
        else:
            filters=['-map','0:v:0','-map','1:a:0','-vf',norm(w,h,fps)]
        ff([*background,'-i',audio,*filters,
            *enc_args(enc),'-pix_fmt','yuv420p','-c:a','aac','-b:a','320k','-ar','48000',
            '-t',cfg['duration'],'-movflags','+faststart',video])
        verify_and_save(out,cfg,video,audio,enc)
    (out/'description.txt').write_text(f'{project.name}\nКороткий ролик · один фон и один трек\n',encoding='utf-8')


def render(project,cfg,files,info):
    out=project/'output'; stamp=out/'approved.json'
    if not stamp.exists() or json.loads(stamp.read_text(encoding='utf-8'))['fingerprint']!=fingerprint(cfg,files): raise ValueError('Approved current preview required')
    if (out/'final.mp4').exists(): raise ValueError('final.mp4 already exists; archive it before rendering again')
    if cfg.get('profile')=='short':
        cfg=cfg | {'duration':short_duration(cfg,info)}
    free=shutil.disk_usage(project).free; estimate=cfg['duration']*(cfg['width']*cfg['height']*cfg['fps']*0.12/8+48000*16)*3
    if free<max(100_000_000,estimate): raise ValueError(f'Insufficient free disk space (conservative estimate: {estimate/1e9:.1f} GB)')
    w,h,f=cfg['width'],cfg['height'],cfg['fps'];main=cfg['duration']-cfg['outro'];a,b=cfg['phase_cuts'];t=cfg['transition'];lengths=[a+t,b-a+t,main-b];enc=encoder(cfg['encoder']);print('Encoder:',enc,flush=True)
    if cfg.get('profile')=='short':
        return render_short(project,cfg,files,info,enc)
    files,info=resolve_masks(project,cfg,files,info)
    with tempfile.TemporaryDirectory(dir=project) as tmp:
        temp=Path(tmp); glow=temp/'glow.ppm'; glow_image(glow,cfg,info); loops=[]
        for i in range(1,4):
            p=temp/f'loop{i}.mp4';pingpong(files[f'bg_{i}'],p,cfg); loops.extend(['-stream_loop','-1','-i',p])
        audio=mix_audio(cfg,files,temp)
        graph=';'.join(f'[{i}:v]{norm(w,h,f)},trim=duration={length},setpts=PTS-STARTPTS,fps={f},settb=AVTB[b{i}]' for i,length in enumerate(lengths))+';'
        graph+=f'[b0][b1]xfade=transition=fade:duration={t}:offset={a},fps={f},settb=AVTB[x];[x][b2]xfade=transition=fade:duration={t}:offset={b}[bg];'
        peak=cfg['peak']*main*f; end=main*f-1; z=cfg['zoom']-1; zoom=f'1+{z}*(0.5-0.5*cos(PI*max(0,min(on/{peak},({end}-on)/({end}-{peak})))))';
        masks,labels=candle_layers.inputs(files,info,6)
        graph+=compose(cfg,info,'bg','3:v','4:v',zoom,main/info['candle']['duration'],masks=labels)+f',tpad=stop_mode=clone:stop_duration=1,trim=duration={main},split[main][tail];[tail]trim=start_frame={round(main*f)-1},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={cfg["outro"]},trim=duration={cfg["outro"]},fade=t=out:st=0:d={min(3,cfg["outro"]/3)}[black];'
        outro=cfg['outro'];fade=min(3,outro/3); graph+=f'[5:v]scale={int(w*.35)//2*2}:{int(h*.55)//2*2}:force_original_aspect_ratio=decrease,format=rgba,fade=t=in:st={fade}:d={fade}:alpha=1,fade=t=out:st={outro-fade}:d={fade}:alpha=1[logo];[black][logo]overlay=(W-w)/2:(H-h)/2,format=yuv420p,trim=duration={outro}[outro];[main][outro]concat=n=2:v=1:a=0,fps={f}[v]'
        video=temp/'final.mp4'; ff([*loops,'-i',files['candle'],'-loop','1','-framerate',f,'-i',glow,'-loop','1','-framerate',f,'-i',files['logo_herb'],*masks,'-i',audio,'-filter_complex',graph,'-map','[v]','-map',f'{6+len(labels)}:a',*enc_args(enc),'-pix_fmt','yuv420p','-c:a','aac','-b:a','320k','-ar','48000','-t',cfg['duration'],'-movflags','+faststart',video]);
        verify_and_save(out,cfg,video,audio,enc)
    def tc(s): return f'{int(s)//60:02d}:{int(s)%60:02d}'
    (out/'description.txt').write_text(f'Лаборатория Magic Svet® | Нейроакустический протокол {cfg["protocol"]}\n\n00:00 — Спокойное начало\n{tc(a)} — Переход к центральной фазе\n{tc(b)} — Светлое разрешение\n{tc(main)} — Финал\n\nРуна: {cfg["rune"] or "уточнить"}\nБотанический состав: {cfg["botanicals"] or "уточнить"}\nАртикул Wildberries: {cfg["wb_article"] or "уточнить"}\n\nХудожественная звуковая композиция. Не является медицинской процедурой.\n',encoding='utf-8')


def init(project, demo=False, short=False, layers=False):
    project=project.resolve();project.mkdir(parents=True,exist_ok=False);(project/'input').mkdir();cfg=DEFAULTS.copy()
    cfg['candle_x']=0.35
    if short:
        cfg.update(profile='short',duration=0,outro=0)
    elif layers and not demo:
        cfg['candle_composite']='auto'
    if demo: cfg.update(duration=18,outro=3,width=640,height=360,fps=24,phase_cuts=[5,10],transition=1,encoder='libx264')
    write_json(project/'project.json',cfg)
    if demo:
        src=project/'input'
        for i,color in enumerate(('0x172138','0x4d3a30','0x8a7950'),1):
            ff(['-f','lavfi','-i',f'color=c={color}:s=640x360:r=24:d=2','-vf','drawbox=x=0:y=280:w=640:h=80:color=0x34302b:t=fill','-c:v','libx264','-threads','2',src/f'bg_{i}.mp4'])
            ff(['-f','lavfi','-i',f'sine=frequency={110*i}:sample_rate=48000:duration=6','-af','volume=0.6',src/f'music_{i}.wav'])
        ff(['-f','lavfi','-i','color=c=black:s=240x320:r=24:d=4','-vf','drawbox=x=90:y=190:w=60:h=100:color=0xc6a36b:t=fill,drawbox=x=116:y=135:w=8:h=55:color=orange:t=fill,drawbox=x=119:y=150:w=3:h=30:color=white:t=fill','-c:v','libx264','-threads','2',src/'candle.mp4'])
        ff(['-f','lavfi','-i','color=c=black:s=320x180','-vf','drawbox=x=130:y=60:w=60:h=60:color=gold:t=5','-frames:v','1','-threads','1',src/'logo_herb.png'])


def main():
    parser=argparse.ArgumentParser(description='Magic Svet Lab Engine '+VERSION);parser.add_argument('command',choices=['doctor','init','init-short','init-layers','demo','analyze','preview','approve','render']);parser.add_argument('project',nargs='?',type=Path);args=parser.parse_args()
    if args.command=='doctor':
        print('Python:',sys.version.split()[0]);print('FFmpeg:',shutil.which('ffmpeg'));print('FFprobe:',shutil.which('ffprobe'));
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'): raise ValueError('FFmpeg and FFprobe must be on PATH')
        print('Encoder:',encoder('auto'));return
    if args.project is None: parser.error('project path required')
    if args.command in ('init','init-short','init-layers','demo'):
        init(args.project,demo=args.command=='demo',short=args.command=='init-short',layers=args.command=='init-layers');return
    project,cfg,files=load(args.project)
    if args.command=='approve': approve(project,cfg,files);return
    info=analyze(project,cfg,files)
    if args.command=='preview': preview(project,cfg,files,info)
    if args.command=='render': render(project,cfg,files,info)

if __name__=='__main__':
    try: main()
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError) as e:
        print(f'ERROR: {e}',file=sys.stderr)
        if isinstance(e,subprocess.CalledProcessError) and e.stderr: print(e.stderr[-3000:],file=sys.stderr)
        sys.exit(1)
