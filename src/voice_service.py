"""Local speech transport. Only the native player's successful delegate event advances a cue."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import platform
import socket
import subprocess
import sys
import tempfile
import time
import wave


def unpack(result):
    if result.get("isError"):
        raise ValueError("Lens control failed")
    return json.loads(result["content"][0]["text"])


PLAYBACK_RATES = ("0.75", "1", "1.25", "1.5", "2")

MANDARIN_VOICE = "com.apple.voice.compact.zh-CN.Tingting"


def spoken_text(scene):
    if scene.get("locale","zh-CN")!="zh-CN":
        raise ValueError("Mandarin narration requires zh-CN")
    text=scene.get("spoken_text",scene["speech"]).strip()
    for identifier,reading in sorted(scene.get("readings",{}).items(),key=lambda pair:-len(pair[0])):
        pattern=r"(?<![A-Za-z0-9_])"+re.escape(identifier)+r"(?![A-Za-z0-9_])"
        text=re.sub(pattern,lambda _:identifier+"，"+reading,text)
    keyword=scene.get("symbol","")
    if keyword and not text.startswith(keyword):text=keyword+"。"+text
    if not text:raise ValueError("Empty narration")
    return text


def utterances(text):
    parts=[]
    for match in re.finditer(r"[A-Za-z_][A-Za-z_0-9]*(?: [A-Za-z_][A-Za-z_0-9]*)*|[^A-Za-z_]+",text):
        part=match.group()
        parts.append(("en-US" if re.match(r"[A-Za-z_]",part) else "zh-CN",part))
    if "".join(part for _,part in parts)!=text:raise ValueError("Incomplete synthesis input")
    return parts


def synthesize_bilingual(player,path,speed,text):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp, wave.open(str(path),"wb") as out:
        out.setparams((1,2,22050,0,"NONE",""))
        for i,(locale,part) in enumerate(utterances(text)):
            if not any(c.isalnum() for c in part):
                out.writeframes(bytes(2*4410))
                continue
            raw=Path(tmp)/f"part-{i}.wav";pcm=Path(tmp)/f"pcm-{i}.wav"
            subprocess.run([player,"synthesize",str(raw),speed,locale],input=part.encode(),check=True)
            subprocess.run(["/usr/bin/afconvert","-f","WAVE","-d","LEI16@22050","-c","1",str(raw),str(pcm)],check=True)
            with wave.open(str(pcm),"rb") as source:out.writeframes(source.readframes(source.getnframes()))



class Narrator:
    def __init__(self, lens):
        self.lens = lens
        self.base = lens.inbox
        self.voice = self.base/"voice"
        self.child = self.temp = None
        self.mute_file=self.base/"voice-muted"
        self.rate_file = self.base/"voice-rate"
        self.rate = self.rate_file.read_text() if self.rate_file.exists() else "1"
        if self.rate not in PLAYBACK_RATES:
            self.rate = "1"
            self.rate_file.unlink(missing_ok=True)
        self.phase = "idle"
        self.token = ""
        self.finished = 0
        self.engine = ""
        self.ahead = None
        self.prefetch_hits = 0
        self.error = ""

    def queue(self):
        return json.loads((self.base/"speech-queue/queue.json").read_text())

    def discard_ahead(self):
        if self.ahead:
            _,(temp,_,_,proc)=self.ahead
            if proc.poll() is None:proc.terminate()
            proc.wait();temp.cleanup()
            self.ahead=None

    def halt(self,keep_ahead=False):
        if not keep_ahead:self.discard_ahead()
        if self.child:
            if self.child.poll() is None:
                self.child.terminate()
            self.child.wait()
            self.child = None
        if self.temp:
            self.temp.cleanup()
            self.temp = None
        self.phase = "idle"

    def confirm(self, q):
        if q["token"] != self.token or q["phase"]!="active":
            raise ValueError("Cue changed")
        surface=json.loads((self.base/"source-surface.json").read_text())
        cue=q["items"][0]["scene"]
        if surface["ticket"]!=q["drawing_ticket"] or surface["boxes"]!=q["boxes"] or surface["target"][-2:]!=[cue["start"],cue["end"]]:
            raise ValueError("Prepared source annotation does not match this cue")
        asset=self.base/("source-cache-"+surface["sha256"]+".png")
        if hashlib.sha256(asset.read_bytes()).hexdigest()!=surface["sha256"]:
            raise ValueError("Prepared source image changed")

    def speak(self):
        q = self.queue()
        self.token = q["token"]
        self.confirm(q)
        (self.base/"voice-owner").write_text(self.token)
        if not (self.voice/"player").is_file():
            raise ValueError("Install the local voice player first")
        item=q["items"][0]
        if self.ahead and self.ahead[0]==item:
            _,job=self.ahead
            self.ahead=None
            self.prefetch_hits+=1
        else:
            self.discard_ahead()
            job=self.synthesize(item["scene"])
        self.temp,self.audio,self.engine,self.child=job
        self.phase = "synthesizing"

    def synthesize(self,scene):
        text=spoken_text(scene)
        speed=float(scene.get("pace",0.85))
        if not 0.6<=speed<=1.2:raise ValueError("pace must be 0.6–1.2")
        temp = tempfile.TemporaryDirectory(dir=self.voice)
        audio = Path(temp.name)/"cue.wav"
        model = self.voice/"vits-melo-tts-zh_en"
        arch = "arm64" if platform.machine()=="arm64" else "x64"
        engine = self.voice/f"sherpa-onnx-v2.0.3-osx-{arch}-shared/bin/sherpa-onnx-offline-tts"
        command = [str(engine),f"--vits-model={model}/model.onnx",f"--vits-tokens={model}/tokens.txt",
                   f"--vits-lexicon={model}/lexicon.txt",f"--vits-dict-dir={model}/dict",
                   "--num-threads=3",f"--output-filename={audio}",text]
        selected=scene.get("voice","kokoro")
        if selected=="melo":
            voice_name="MeloTTS"
            command.insert(-1,f"--speed={speed}")
            proc=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif selected in {"kokoro","kokoro-58","kokoro-68"}:
            speaker=58 if selected=="kokoro-58" else 68
            voice_name=f"Kokoro v1.1-zh bilingual male {speaker}"
            network=self.voice/"kokoro-int8-multi-lang-v1_1"
            command=[str(engine),f"--kokoro-model={network}/model.int8.onnx",f"--kokoro-voices={network}/voices.bin",
                     f"--kokoro-tokens={network}/tokens.txt",f"--kokoro-lexicon={network}/lexicon-us-en.txt,{network}/lexicon-zh.txt",
                     f"--sid={speaker}",f"--speed={speed}","--num-threads=3",f"--output-filename={audio}",text]
            proc=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif selected=="tingting":
            voice_name=MANDARIN_VOICE
            command=[str(self.voice/"player"),"synthesize",str(audio),str(speed)]
            if re.search(r"[A-Za-z_]",text):
                voice_name+=" + com.apple.voice.compact.en-US.Samantha"
                command=[sys.executable,"-B",__file__,"--bilingual",str(self.voice/"player"),str(audio),str(speed)]
            proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            proc.stdin.write(text.encode("utf-8"));proc.stdin.close()
        else:
            raise ValueError("Unknown Mandarin voice")
        return temp,audio,voice_name,proc

    def event(self, event, token):
        if event=="ended":
            import docent
            return unpack(docent.run("c_playback",dict(event=event,token=token),self.base,self.lens.call,player_callback=True))
        return unpack(self.lens.call("c_playback",dict(event=event,token=token)))

    def tick(self):
        if not self.child:
            return
        q = self.queue()
        if q["token"]!=self.token or q["phase"]!="active":
            self.halt()
            return
        if self.child.poll() is None:
            return
        if self.child.returncode:
            raise ValueError(self.phase+" failed with exit "+str(self.child.returncode))
        if self.phase=="synthesizing":
            self.confirm(q)
            self.child = subprocess.Popen([str(self.voice/"player"),str(self.audio),str(self.mute_file),str(Path(self.temp.name)/"started"),str(self.rate_file)],stdout=subprocess.PIPE)
            self.phase = "playing"
            if len(q["items"])>1:
                item=q["items"][1]
                self.ahead=(item,self.synthesize(item["scene"]))
            return
        if self.child.stdout.read().strip()!=b"didFinishPlaying":
            raise ValueError("Missing native playback completion")
        self.finished += 1
        record=self.voice/"last-completion.json"
        temp=record.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(engine=self.engine,locale="zh-CN",timestamp=time.time(),
                                        event="audioPlayerDidFinishPlaying")))
        os.replace(temp,record)
        self.halt(keep_ahead=True)
        result = self.event("ended",self.token)
        if not result.get("finished"):
            self.speak()
        else:
            self.discard_ahead()
            self.phase = "finished"

    def control(self, action, index, expected=None):
        narrate_previous=action in {"讲前一条","上一条","再讲上一条","speak_previous"}
        if narrate_previous:action="previous"
        if action in {"set_rate", "cycle_rate"}:
            if expected and self.queue()["token"] != expected:
                raise ValueError("Stale playback speed request")
            rate = index if action == "set_rate" else PLAYBACK_RATES[(PLAYBACK_RATES.index(self.rate)+1) % len(PLAYBACK_RATES)]
            if rate not in PLAYBACK_RATES:
                raise ValueError("Choose a supported playback speed")
            temp = self.rate_file.with_suffix(".tmp")
            temp.write_text(rate)
            os.replace(temp, self.rate_file)
            self.rate = rate
            return self.status()
        if action in {"mute","unmute"}:
            if expected and self.queue()["token"]!=expected:raise ValueError("Stale mute request")
            if action=="mute":self.mute_file.touch(mode=0o600)
            else:self.mute_file.unlink(missing_ok=True)
            return self.status()
        if action!="status":
            if action not in {"start","resume","skip","skip_block","skip_page","previous","jump","stop","question","cancel"}:
                raise ValueError("Unknown voice action")
            q=self.queue()
            if expected and q["token"]!=expected:raise ValueError("Superseded start request")
            if action=="previous":
                from docent import previous_block
                if previous_block(q) is None:
                    if not narrate_previous:return dict(self.status(),boundary="first_block")
                    action="jump";index="0"
            if action=="jump" and not 0<=int(index)<len(q["playlist"]):raise ValueError("Unknown source block")
            if action=="question" and index and not 0<=int(index)<=q["items"][0]["index"]:
                raise ValueError("Invalid question target")
            self.halt()
            self.error=""
            if action=="question":
                unpack(self.lens.call("c_queue_question",dict(token=q["token"],index=index or str(q["items"][0]["index"]))))
                self.phase="paused"
            elif action in {"stop","cancel"}:
                self.event("stop",q["token"])
            elif action=="jump":
                unpack(self.lens.call("c_queue_jump",dict(token=q["token"],index=index)))
                self.speak()
            else:
                if action in {"resume","skip","skip_block","skip_page","previous"}:
                    result=self.event(action,q["token"])
                    if result.get("paused"):
                        if narrate_previous:self.event("resume",result["token"])
                        else:
                            self.phase="paused"
                            return self.status()
                    if result.get("finished"):
                        self.phase="finished"
                        return self.status()
                elif action!="start":
                    raise ValueError("Unknown voice action")
                self.speak()
        return self.status()

    def status(self):
        surface="none"
        try:
            revision=json.loads((self.base/"source-surface.json").read_text())["revision"]
            surface="cached"
            receipt=(self.base/"source-view-receipt").read_text().split()
            if len(receipt)==2 and receipt[1]==revision and receipt[0] in {"drawn","visible"}:
                surface=receipt[0]+"_at_receipt"
        except (FileNotFoundError,KeyError,ValueError):
            pass
        started=bool(self.phase=="playing" and self.temp and (Path(self.temp.name)/"started").is_file())
        return dict(cue_token=self.token if self.phase in {"playing","synthesizing"} else "",audio_started=started,surface=surface,phase=self.phase,playback_rate=float(self.rate),muted=self.mute_file.exists(),engine=self.engine,locale="zh-CN",completed_callbacks=self.finished,prefetch_hits=self.prefetch_hits,error=self.error)


def server(lens):
    endpoint=lens.inbox/"voice.sock"
    with (lens.inbox/"voice-server.lock").open("a") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        os.umask(0o077)
        endpoint.unlink(missing_ok=True)
        narrator=Narrator(lens)
        button_state=None
        try:
            restored=narrator.queue()["phase"]
            if restored in {"question","finished"}:narrator.phase="paused" if restored=="question" else "finished"
        except (KeyError,FileNotFoundError):
            pass
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(endpoint));sock.listen(4);sock.settimeout(.06)
            while True:
                try:
                    narrator.tick()
                except Exception as exc:
                    narrator.halt();narrator.error=str(exc);narrator.phase="error"
                transport="hidden"
                if narrator.phase in {"playing","synthesizing"}:transport="pause"
                elif narrator.phase=="paused":transport="resume"
                elif narrator.phase=="finished":transport="replay"
                try:token=narrator.queue()["token"] if transport!="hidden" else ""
                except FileNotFoundError:token="";transport="hidden"
                muted=narrator.mute_file.exists()
                from docent import previous_block
                back=bool(token and previous_block(narrator.queue()) is not None)
                if button_state!=(transport,token,muted,back,narrator.rate):
                    button_state=transport,token,muted,back,narrator.rate
                    record=lens.inbox/"voice-button.json"
                    tmp=record.with_suffix(".tmp")
                    tmp.write_text(json.dumps(dict(action=transport,token=token,rate=narrator.rate,back="yes" if back else "no",muted="yes" if muted else "no")))
                    os.replace(tmp,record)
                try:
                    conn,_=sock.accept()
                except socket.timeout:
                    continue
                with conn:
                    conn.settimeout(5)
                    try:
                        with conn.makefile("rb") as reader:
                            request=json.loads(reader.readline(8192))
                        response=narrator.control(request["action"],request["index"],request.get("expected"))
                    except Exception as exc:
                        response=dict(error=str(exc))
                    try:
                        conn.sendall(json.dumps(response).encode())
                    except BrokenPipeError:
                        pass


def request(base,args):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(12)
        for attempt in range(40):
            try:
                client.connect(str(base/"voice.sock"))
                break
            except (FileNotFoundError,ConnectionRefusedError):
                if attempt==0:
                    subprocess.Popen([sys.executable,"-B",__file__],stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
                time.sleep(.05)
        client.sendall(json.dumps(args).encode()+b"\n")
        with client.makefile("rb") as reader:
            reply=json.load(reader)
        return {"content":[{"type":"text","text":json.dumps(reply)}],"isError":bool(reply.get("error"))}


if __name__=="__main__":
    if sys.argv[1:2]==["--bilingual"]:
        synthesize_bilingual(sys.argv[2],Path(sys.argv[3]),sys.argv[4],sys.stdin.read())
    else:
        import lens_mcp
        server(lens_mcp)
