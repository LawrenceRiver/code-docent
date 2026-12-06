"""Local speech transport. Only the native player's successful delegate event advances a cue."""
import fcntl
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


def unpack(result):
    if result.get("isError"):
        raise ValueError("Lens control failed")
    return json.loads(result["content"][0]["text"])


MANDARIN_VOICE = "com.apple.voice.compact.zh-CN.Tingting"


def spoken_text(scene):
    if scene.get("locale","zh-CN")!="zh-CN":
        raise ValueError("Mandarin narration requires zh-CN")
    text=scene.get("spoken_text",scene["speech"]).strip()
    for identifier,reading in sorted(scene.get("readings",{}).items(),key=lambda pair:-len(pair[0])):
        text=re.sub(r"(?<![A-Za-z0-9_])"+re.escape(identifier)+r"(?![A-Za-z0-9_])",lambda _:reading,text)
    if not text or re.search(r"[A-Za-z]",text):
        raise ValueError("Supply a Chinese spoken_text or semantic readings for Latin identifiers")
    return text


class Narrator:
    def __init__(self, lens):
        self.lens = lens
        self.base = lens.inbox
        self.voice = self.base/"voice"
        self.child = self.temp = None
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
        reply = self.lens.deliver("confirm_ink",[json.dumps(q["boxes"]),q["drawing_ticket"]])
        if reply["content"][0]["text"]!="drawn":
            raise ValueError("Native ink drawing unconfirmed")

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
        if scene.get("voice","tingting")=="melo":
            voice_name="MeloTTS"
            command.insert(-1,f"--speed={speed}")
            proc=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        elif scene.get("voice","tingting")=="tingting":
            voice_name=MANDARIN_VOICE
            command=[str(self.voice/"player"),"synthesize",str(audio),str(speed)]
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
            self.child = subprocess.Popen([str(self.voice/"player"),str(self.audio)],stdout=subprocess.PIPE)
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
        if action!="status":
            if action not in {"start","resume","skip","stop","question","cancel"}:
                raise ValueError("Unknown voice action")
            q=self.queue()
            if expected and q["token"]!=expected:raise ValueError("Superseded start request")
            if action=="question" and index and not 0<=int(index)<=q["items"][0]["index"]:
                raise ValueError("Invalid question target")
            self.halt()
            self.error=""
            if action=="question":
                unpack(self.lens.call("c_queue_question",dict(token=q["token"],index=index or str(q["items"][0]["index"]))))
                self.phase="paused"
            elif action in {"stop","cancel"}:
                self.event("stop",q["token"])
            else:
                if action in {"resume","skip"}:
                    result=self.event(action,q["token"])
                    if result.get("finished"):
                        self.phase="finished"
                        return self.status()
                elif action!="start":
                    raise ValueError("Unknown voice action")
                self.speak()
        return self.status()

    def status(self):
        return dict(phase=self.phase,engine=self.engine,locale="zh-CN",completed_callbacks=self.finished,prefetch_hits=self.prefetch_hits,error=self.error)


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
        with socket.socket(socket.AF_UNIX) as sock:
            sock.bind(str(endpoint));sock.listen(4);sock.settimeout(.06)
            while True:
                try:
                    narrator.tick()
                except Exception as exc:
                    narrator.halt();narrator.error=str(exc);narrator.phase="error"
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
    import lens_mcp
    server(lens_mcp)
