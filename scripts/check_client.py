"""Exercise the installed server, including on-screen rendering on Desktop Two."""
import json
from pathlib import Path
import subprocess
import sys
import time
import tempfile
import os

base=Path.home()/"Library/Application Support/TeachingLens"
server=base/"讲解放大镜.app/Contents/Resources/lens_mcp.py"

class Client:
    def __init__(self):
        self.p=subprocess.Popen(["/usr/bin/python3","-B",str(server)],text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.rpc("initialize",{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"docent-check","version":"1"}})
        self.p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');self.p.stdin.flush()

    def rpc(self,method,params):
        self.p.stdin.write(json.dumps(dict(jsonrpc="2.0",id=1,method=method,params=params))+"\n");self.p.stdin.flush()
        reply=json.loads(self.p.stdout.readline())
        if "error" in reply: raise ValueError(reply["error"])
        return reply["result"]

    def call(self,name,**args):
        reply=self.rpc("tools/call",{"name":name,"arguments":args})
        if reply.get("isError"): raise RuntimeError(reply)
        text=reply["content"][0]["text"]
        return json.loads(text) if text.startswith("{") else text

    def close(self):
        self.p.stdin.close();self.p.wait()

if __name__=="__main__":
    # The default test has a real JSON-RPC client/server and a file-only display boundary.
    # Opt in explicitly when testing against the user's installed desktop renderer.
    if "--desktop" not in sys.argv:
        import shutil
        sandbox=tempfile.TemporaryDirectory()
        root=Path(sandbox.name)
        source=Path(__file__).resolve().parents[1]/"src"
        base=root/"session"
        server=root/"lens_mcp.py"
        shutil.copyfile(source/"docent.py",root/"docent.py")
        shutil.copyfile(source/"voice_service.py",root/"voice_service.py")
        module=root/"docent.py"
        fake=module.read_text()
        a=fake.index("    script = ",fake.index("def verify_editor"))
        b=fake.index("def check_receipt",a)
        module.write_text(fake[:a]+"""    if (Path(__file__).parent/"wrong-editor").exists():raise ValueError("Wrong foreground editor")

"""+fake[b:])
        code=(source/"lens_mcp.py").read_text()
        code=code.replace('inbox = Path.home() / "Library/Application Support/TeachingLens"', 'inbox=Path('+repr(str(base))+')')
        first=code.index("def deliver(")
        last=code.index("for line in sys.stdin:",first)
        code=code[:first]+'''def deliver(name, values):
    if name=="annotate":
        boxes=json.loads(values[0])
        (inbox/"boxes.json").write_text(values[0])
        return {"content":[{"type":"text","text":f"已标注 {len(boxes)} 处"}]}
    if name=="lesson_read":
        t=values[0]
        if (inbox/"denied").exists() or (inbox/"no-frame").exists():
            return {"content":[{"type":"text","text":json.dumps(dict(source="none",matched=False,reason="blocked"))}]}
        import base64
        png=base64.b64encode((inbox/"lesson.png").read_bytes()).decode()
        return {"content":[{"type":"text","text":json.dumps(dict(image=png,source="live",matched=True,ticket=t))}]}
    if name=="lesson_verify":
        return {"content":[{"type":"text","text":"visible "+values[0]}]}
    if name=="lesson_neighbors":
        assert len(json.loads(values[0]))==3
        return {"content":[{"type":"text","text":"three definitions visible"}]}
    assert name == "lesson_image" and (inbox/"lesson.png").is_file()
    (inbox/"last-test-geometry.json").write_text(values[0])
    fault=inbox/"fault"
    receipt=fault.read_text() if fault.exists() else "presented "+json.loads(values[0])["ticket"]
    return {"content":[{"type":"text","text":receipt}]}

'''+code[last:]
        server.write_text(code)
    c=Client()
    assert {"c_open","c_plan","c_step","c_aside"} <= {tool["name"] for tool in c.rpc("tools/list",{})["tools"]}
    root=Path(__file__).resolve().parents[1]/"examples/counter"
    if "--desktop" not in sys.argv:
        scratch=Path(sandbox.name)/"sample"
        shutil.copytree(root,scratch)
        (scratch/"third.c").write_text("int third(void){return 3;}\n")
        root=scratch
    opened=c.call("c_open",project=str(root))
    assert opened["function"]=="main.c:main" and "counter.h" in opened["evidence"]["sources"]
    # A synthetic editor-image fixture exercises the real optical path without capturing personal windows.
    import tempfile
    from xml.sax.saxutils import escape
    from shutil import which
    temp=tempfile.TemporaryDirectory()
    views={}
    for name,file in [("main","main.c"),("twice","counter.c")]:
        rows=(root/file).read_text().splitlines()
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="914" height="914"><rect width="914" height="914" fill="#26231f"/>'
        for i,row in enumerate(rows):
            svg+=f'<text x="90" y="{186+i*20}" fill="#ecdcc7" font-size="16" font-family="Menlo" xml:space="preserve">{escape(row)}</text>'
        target=Path(temp.name)/(name+".png")
        subprocess.run([which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert","-o",str(target)],input=(svg+"</svg>").encode(),check=True)
        views[file+":"+name]=dict(image=str(target),anchor=1,center=180,x=90,advance=9.63,pitch=20)
    c.call("c_bind",views=json.dumps(views))
    scenes=[
        dict(phase="overview",function="main",start=4,end=9,speech="把三件物品按每件两份计数，输出六。"),
        dict(phase="block",function="main",start=6,end=7,symbol="twice",speech="twice 计算份数，标准库 printf 输出结果。"),
        dict(phase="recap",function="main",start=4,end=9,speech="项目函数 twice 负责换算份数。"),
        dict(phase="definition",function="twice",start=3,end=6,speech="每件两份，返回输入件数的两倍。")]
    prepared=c.call("c_plan",scenes=json.dumps(scenes))
    assert "speech" not in prepared
    if "--desktop" not in sys.argv:
        def blocked(fn):
            try:fn()
            except (ValueError,RuntimeError):return
            raise AssertionError("Expected speech gate to block")
        blocked(lambda:c.call("c_release",ticket=prepared["ticket"]))
        prepared=c.call("c_step",action="first")
        token=prepared["ticket"]
        pixels=c.rpc("tools/call",{"name":"lens_read","arguments":{"ticket":token}})
        assert pixels["content"][1]["type"]=="image"
        import base64
        assert base64.b64decode(pixels["content"][1]["data"]).startswith(bytes.fromhex("89504e470d0a1a0a"))
        assert c.call("c_release",ticket=token)["speech"]==scenes[0]["speech"]
        blocked(lambda:c.call("c_release",ticket=token))
        for cause in ("denied","no-frame"):
            token=c.call("c_step",action="first")["ticket"]
            flag=base/cause;flag.touch()
            blocked_frame=c.rpc("tools/call",{"name":"lens_read","arguments":{"ticket":token}})
            assert all(item["type"]!="image" for item in blocked_frame["content"])
            blocked(lambda:c.call("c_release",ticket=token));flag.unlink()
        for bad in ("queued","presented old-token","Not visible","no renderer acknowledgement"):
            fault=base/"fault";fault.write_text(bad)
            blocked(lambda:c.call("c_step",action="first"))
            assert not (base/"pending-speech.json").exists()
            fault.unlink()
        flag=Path(sandbox.name)/"wrong-editor";flag.touch()
        blocked(lambda:c.call("c_step",action="first"));flag.unlink()
        prepared=c.call("c_step",action="first")
        record=base/"pending-speech.json"
        v=json.loads(record.read_text());v["deadline"]=0;record.write_text(json.dumps(v))
        blocked(lambda:c.call("c_release",ticket=prepared["ticket"]))
        prepared=c.call("c_step",action="first")
    frame=(base/"lesson.png").read_bytes()
    for _ in range(100):
        if (base/"lookahead"/(prepared["generation"]+".png")).exists():break
        time.sleep(.03)
    if "--desktop" not in sys.argv:
        assert json.loads((base/"last-test-geometry.json").read_text())["bounds"]==[]
    assert frame==(base/"lesson.png").read_bytes()
    assert (base/"lookahead"/(prepared["generation"]+".png")).exists()
    step=c.call("c_step",action="next")
    assert step["phase"]=="block" and step["preparation"]=="prefetch-hit"
    if "--desktop" not in sys.argv:
        assert json.loads((base/"last-test-geometry.json").read_text())["bounds"]==[]
        c.call("c_view",mode="focus")
        bounds=json.loads((base/"last-test-geometry.json").read_text())["bounds"]
        assert bounds[3]==40 and 0<bounds[2]<914
        near=c.call("c_neighbors",names="[]")
        assert near["functions"]==["main.c:main","counter.c:twice","third.c:third"] and near["index"]==1
        c.call("c_view",mode="context")
        assert json.loads((base/"last-test-geometry.json").read_text())["bounds"]==[]
    assert c.call("c_aside",speech="三乘二得六。",note="3 × 2 = 6")["index"]==1
    assert c.call("c_step",action="skip")["phase"]=="recap"
    assert c.call("c_step",action="我懂了")["function"]=="counter.c:twice"
    c.call("c_step",action="first")
    import shutil
    for cached in (base/"lookahead").glob("*.png"):cached.unlink()
    # Force a miss after the worker completes.
    time.sleep(.4)
    for cached in (base/"lookahead").glob("*.png"):cached.unlink()
    assert c.call("c_step",action="next")["preparation"]=="fallback"
    c.call("c_step",action="skip")
    c.call("c_step",action="next")
    c.close();c=Client()
    assert c.call("c_step",action="repeat")["index"]==3
    assert c.call("c_step",action="first")["phase"]=="overview"
    if "--desktop" not in sys.argv:
        scenes.insert(2,dict(scenes[1],speech="第二处。"))
        c.call("c_plan",scenes=json.dumps(scenes))
        turn=c.call("c_playback",event="start",token="")
        def neutral():
            return (base/"lesson.png").read_bytes()==Path(views["main.c:main"]["image"]).read_bytes()
        assert neutral() and turn["ready"]==4 and "speech" not in turn
        blocked(lambda:c.call("c_step",action="next"))
        assert neutral()
        for index in range(len(scenes)):
            assert turn["index"]==index and turn["ready"]==min(4,len(scenes)-index)
            old=turn["token"]
            turn=c.call("c_playback",event="begin",token=old)
            blocked(lambda:c.call("c_playback",event="begin",token=old))
            token=turn["ticket"]
            if index==1:
                assert not neutral()
                turn=c.call("c_playback",event="skip",token=token)
                assert neutral()
                blocked(lambda:c.call("c_release",ticket=token))
                continue
            c.rpc("tools/call",{"name":"lens_read","arguments":{"ticket":token}})
            handoff=c.call("c_release",ticket=token)["playback_token"]
            turn=c.call("c_playback",event="ended",token=handoff)
            blocked(lambda:c.call("c_playback",event="ended",token=handoff))
        assert turn["finished"]
        custom=[dict(scenes[1],speech=f"Sentence {i}") for i in range(5)]
        for rejected in ("Not visible","queued","presented another-cue"):
            ready=c.call("c_queue_prepare",scenes=json.dumps(custom))
            assert ready["ready"]==4 and neutral() and "speech" not in ready
            (base/"fault").write_text(rejected)
            failed=c.call("c_playback",event="begin",token=ready["token"])
            assert failed["presented"] is False and "speech" not in failed
            assert not (base/"pending-speech.json").exists()
            blocked(lambda:c.call("c_release",ticket=failed["token"]))
            (base/"fault").unlink()
            c.call("c_playback",event="stop",token=failed["token"])
            assert neutral()
        ready=c.call("c_queue_prepare",scenes=json.dumps(custom))
        assert neutral() and len(list((base/"speech-queue").glob("*.png")))==4
        active=c.call("c_playback",event="begin",token=ready["token"])
        assert not neutral() and "speech" not in active
        blocked(lambda:c.call("c_release",ticket=active["ticket"]))
        c.call("c_playback",event="stop",token=active["ticket"])
        turn=c.call("c_playback",event="start",token="")
        c.call("c_playback",event="stop",token="")
        blocked(lambda:c.call("c_playback",event="begin",token=turn["token"]))
        sidebar=base/"queue.md"
        (base/"placement.json").write_text("[0,0,914,914,1.15]")
        turn=c.call("c_queue_sidebar",scenes=json.dumps(custom),markdown=str(sidebar))
        assert turn["ready"]==4 and turn["ink"] and not turn["audio_verified"]
        (base/"voice-owner").write_text(turn["token"])
        blocked(lambda:c.call("c_playback",event="ended",token=turn["token"]))
        (base/"voice-owner").unlink()
        assert sidebar.read_text().count("已预备")==3 and "Sentence 4" not in sidebar.read_text()
        assert len(json.loads((base/"source-surface.json").read_text())["boxes"])==1
        assert (base/"speech-queue/4.png").is_file()
        word=c.call("c_word_cue",token=turn["token"],ordinal="1",symbol="printf")
        assert word["marks"]==2 and word["word"]==1
        blocked(lambda:c.call("c_word_cue",token=turn["token"],ordinal="1",symbol="printf"))
        turn=c.call("c_playback",event="ended",token=turn["token"])
        assert turn["ready"]==4 and "Sentence 0" not in sidebar.read_text() and "Sentence 4" in sidebar.read_text()
        previous=turn["token"]
        aside=c.call("c_queue_question",token=previous,index="0")
        assert aside["index"]==0 and aside["ready"]==4 and "追问中" in sidebar.read_text()
        blocked(lambda:c.call("c_playback",event="ended",token=previous))
        blocked(lambda:c.call("c_playback",event="ended",token=aside["token"]))
        blocked(lambda:c.call("c_playback",event="delivered",token=aside["token"]))
        turn=c.call("c_playback",event="resume",token=aside["token"])
        assert turn["index"]==0 and turn["ink"] and turn["speech"]=="Sentence 0"
        old=turn["token"]
        turn=c.call("c_playback",event="ended",token=old)
        assert turn["index"]==1 and turn["speech"]=="Sentence 1"
        blocked(lambda:c.call("c_playback",event="ended",token=old))
        c.call("c_playback",event="stop",token=turn["token"])
        assert "已停止" in sidebar.read_text() and json.loads((base/"source-surface.json").read_text())["boxes"]==[]
        grouped=[dict(scene,page=("first" if i<3 else "second"),block=("a" if i<2 else "b"),members=["甲组","乙组"],details={"example":"按键查询"}) for i,scene in enumerate(custom)]
        for pause in [False,True]:
            for action,wanted in [("skip_block",2),("skip_page",3)]:
                turn=c.call("c_queue_sidebar",scenes=json.dumps(grouped),markdown=str(sidebar))
                assert "甲组、乙组" in sidebar.read_text() and "按键查询" in sidebar.read_text()
                assert (base/"lesson.png").read_bytes()!=Path(views["main.c:main"]["image"]).read_bytes()
                if pause:turn=c.call("c_queue_question",token=turn["token"],index="0")
                old=turn["token"]
                turn=c.call("c_playback",event=action,token=old)
                assert turn["index"]==wanted and bool(turn.get("paused"))==pause
                blocked(lambda:c.call("c_playback",event="ended",token=old))
                if pause:
                    turn=c.call("c_playback",event="resume",token=turn["token"])
                    assert turn["index"]==wanted
                if wanted==3:
                    turn=c.call("c_playback",event="skip_page",token=turn["token"])
                    assert turn["finished"]
                else:c.call("c_playback",event="stop",token=turn["token"])
    c.close()
    print("Verified discovery, overview, symbol, in-place aside, skip, recap, definition and reload")
