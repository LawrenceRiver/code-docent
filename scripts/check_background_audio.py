"""Silent macOS playback test using the real player and an isolated source-only queue."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import docent
from voice_service import Narrator


def main():
    installed=Path.home()/"Library/Application Support/TeachingLens/voice/player"
    parser=argparse.ArgumentParser()
    parser.add_argument("--player",type=Path,default=installed)
    installed=parser.parse_args().player.resolve()
    with tempfile.TemporaryDirectory() as folder:
        base=Path(folder)
        voice=base/"voice";voice.mkdir()
        (voice/"player").symlink_to(installed)
        project=Path(__file__).resolve().parents[1]/"examples/counter"
        sources,_,defs,key=docent.index_project(project)
        image=base/"bound.png"
        subprocess.run([shutil.which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert","-o",str(image)],
                       input=b'<svg xmlns="http://www.w3.org/2000/svg" width="914" height="914"/>',check=True)
        view=dict(image=str(image),anchor=1,center=180,x=90,advance=9.6,pitch=20)
        state=dict(project=str(project),main=key,sources=sources,defs=defs,views={key:view})
        (base/"code-docent-session.json").write_text(json.dumps(state))
        (base/"placement.json").write_text("[0,0,914,914,1.15]")
        def call(name,args):
            assert name in docent.TOOLS, "Source narration attempted a renderer or UI operation: "+name
            return docent.run(name,args,base,call)
        lens=SimpleNamespace(inbox=base,call=call)
        narrator=Narrator(lens)
        def silent(scene):
            tmp=tempfile.TemporaryDirectory(dir=voice)
            wav=Path(tmp.name)/"silent.wav"
            with wave.open(str(wav),"wb") as out:
                out.setparams((1,2,16000,0,"NONE",""));out.writeframes(bytes(64000))
            return tmp,wav,"silent fixture",subprocess.Popen(["/usr/bin/true"])
        narrator.synthesize=silent
        scenes=[dict(function=key,start=6,end=7,phase="block",speech="一段。",page=page,block=block)
                for page,block in [("a","i"),("a","i"),("a","ii"),("b","iii"),("b","iv")]]
        scenes[0]["visual"]=dict(keywords=["alpha","beta"],image=str(image))
        def prepare():call("c_queue_sidebar",dict(scenes=json.dumps(scenes),markdown=str(base/"queue.md")))
        def wait_for(condition):
            limit=time.monotonic()+10
            while not condition():
                if time.monotonic()>limit:raise TimeoutError
                narrator.tick();time.sleep(.02)
        prepare()
        narrator.control("mute","");narrator.control("start","")
        wait_for(lambda:narrator.phase=="playing")
        wait_for(lambda:narrator.status()["audio_started"])
        def applied():
            path=Path(narrator.temp.name)/"applied-rate"
            return tuple(map(float,path.read_text().split())) if path.exists() else ()
        wait_for(lambda:applied() and applied()[0]==1)
        time.sleep(.25)
        same_player=narrator.child
        narrator.control("set_rate","2")
        wait_for(lambda:applied()[0]==2)
        assert applied()[1]>.15 and same_player is narrator.child
        narrator.control("question","")
        narrator.control("set_rate","0.75")
        assert narrator.phase=="paused" and narrator.child is None
        narrator.control("skip_block","")
        assert narrator.phase=="paused" and narrator.queue()["items"][0]["index"]==2
        narrator.control("unmute","")
        assert narrator.phase=="paused"
        narrator.control("resume","")
        wait_for(lambda:narrator.phase=="playing")
        wait_for(lambda:applied() and applied()[0]==0.75)
        narrator.control("skip_page","")
        assert narrator.queue()["items"][0]["index"]==3
        wait_for(lambda:narrator.phase=="playing")
        narrator.control("mute","")
        narrator.control("question","")
        narrator.control("previous","")
        assert narrator.phase=="paused" and narrator.queue()["items"][0]["index"]==2
        narrator.control("再讲上一条","")
        wait_for(lambda:narrator.status()["audio_started"])
        assert narrator.queue()["items"][0]["index"]==0 and narrator.status()["muted"]
        assert narrator.control("previous","")["boundary"]=="first_block"
        old=narrator.token
        narrator.control("讲前一条","")
        wait_for(lambda:narrator.status()["audio_started"])
        assert narrator.token!=old and narrator.queue()["items"][0]["index"]==0
        assert json.loads((base/"teaching-points.json").read_text())["visual"]["image"]==str(image)
        narrator.control("jump","4")
        assert not json.loads((base/"teaching-points.json").read_text())["visual"]
        wait_for(lambda:narrator.status()["audio_started"])
        narrator.control("jump","0")
        wait_for(lambda:narrator.status()["audio_started"])
        old=narrator.token
        narrator.control("jump","0")
        wait_for(lambda:narrator.status()["audio_started"])
        assert old!=narrator.token
        narrator.control("skip_page","")
        wait_for(lambda:narrator.phase=="finished")
        assert narrator.status()["playback_rate"]==0.75
        assert narrator.finished==2 and narrator.prefetch_hits>=1 and narrator.status()["muted"]
        print("Two real delegate completions, paused block skip, playing page skip, mute, and cache handoff; no UI calls.")


if __name__=="__main__":main()
