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
        code=(source/"lens_mcp.py").read_text()
        code=code.replace('inbox = Path.home() / "Library/Application Support/TeachingLens"', 'inbox=Path('+repr(str(base))+')')
        first=code.index("def deliver(")
        last=code.index("for line in sys.stdin:",first)
        code=code[:first]+'''def deliver(name, values):
    if name=="lesson_neighbors":
        assert len(json.loads(values[0]))==3
        return {"content":[{"type":"text","text":"three definitions visible"}]}
    assert name == "lesson_image" and (inbox/"lesson.png").is_file()
    (inbox/"last-test-geometry.json").write_text(values[0])
    return {"content":[{"type":"text","text":"讲解画面已提交"}]}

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
    c.close()
    print("Verified discovery, overview, symbol, in-place aside, skip, recap, definition and reload")
