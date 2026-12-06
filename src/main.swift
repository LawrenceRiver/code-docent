import Cocoa
import CryptoKit
import ScreenCaptureKit

let app = NSApplication.shared
let control = Notification.Name("local.lawrence.teachinglens.control")
if CommandLine.arguments.count > 1 {
    let a = Array(CommandLine.arguments.dropFirst())
    let valid: Bool
    switch a.first {
    case "note": valid = a.count >= 2
    case "zoom": valid = a.count == 2 && (Double(a[1]).map { (1...8).contains($0) } ?? false)
    case "region": valid = a.count == 5 && a.dropFirst().allSatisfy { Double($0)?.isFinite == true } && Double(a[3])! >= 4 && Double(a[4])! >= 4
    case "select": valid = a.count == 1
    default: valid = false
    }
    guard valid else { print("note TEXT | zoom 1…8 | region X Y WIDTH HEIGHT (主屏左上角为原点，单位为点) | select"); exit(2) }
    DistributedNotificationCenter.default().postNotificationName(control, object:nil,userInfo:["args":a],deliverImmediately:true)
    exit(0)
}
class Picker: NSView {
    var start = CGPoint.zero, box = CGRect.zero
    var finish: ((CGRect?) -> Void)?
    override var acceptsFirstResponder: Bool { true }
    override func mouseDown(with e:NSEvent){ start=convert(e.locationInWindow,from:nil) }
    override func mouseDragged(with e:NSEvent){let p=convert(e.locationInWindow,from:nil);box=CGRect(x:min(p.x,start.x),y:min(p.y,start.y),width:abs(p.x-start.x),height:abs(p.y-start.y));needsDisplay=true}
    override func mouseUp(with e:NSEvent){mouseDragged(with:e);finish?(box.width>=4 && box.height>=4 ? box:nil)}
    override func keyDown(with e:NSEvent){if e.keyCode==53 {finish?(nil)}}
    override func draw(_ dirtyRect:NSRect){NSColor.black.withAlphaComponent(0.19).setFill();bounds.fill();NSColor.white.setStroke();NSBezierPath(rect:box).stroke()}
}
class InkView:NSView {
    override var isFlipped:Bool {true}
    var generation=0, drawnGeneration = -1
    var boxes=[[CGFloat]](){didSet{generation += 1;needsDisplay=true}}
    override func draw(_ dirty:NSRect){
        drawnGeneration=generation
        NSColor(calibratedRed:1,green:0.76,blue:0.39,alpha:0.96).setStroke()
        for (index,b) in boxes.enumerated() where b.count==4 {
            let phase=Double(index)*1.7
            var last=CGPoint.zero
            for j in 0...180 {
                let progress=Double(j)/180
                let t=progress*2*Double.pi*1.015 + 3.9 + 0.26*sin(phase)
                func curve(_ v:Double)->Double{(v<0 ? -1:1)*pow(abs(v),0.52)}
                let x=b[0]+b[2]/2+(b[2]/2+2.5)*curve(cos(t))+0.85*sin(t*3+phase)
                let y=b[1]+b[3]/2+(b[3]/2+0.1)*curve(sin(t))+0.68*sin(t*3+phase)+0.42*cos(t*5+phase)
                let point=CGPoint(x:x,y:y)
                if j>0 {
                    let path=NSBezierPath();path.move(to:last);path.line(to:point);path.lineCapStyle = .round
                    path.lineWidth=(1.28+0.28*sin(t+phase)+0.17*cos(3*t))*max(0.18,min(1,progress*22,(1-progress)*15))
                    path.stroke()
                }
                last=point
            }
        }
    }
}
class DragStrip:NSView {
    var togglePin:(()->Void)?
    var pinned=true, overPin=false, pinClick=false
    var arcCenter:CGPoint {CGPoint(x:bounds.maxX-24,y:bounds.maxY-24)}
    var pinBox:CGRect{
        let delta=23.5/sqrt(2.0)
        return CGRect(x:arcCenter.x+delta-6,y:arcCenter.y+delta-6,width:12,height:12)
    }
    func hitsArc(_ p:CGPoint)->Bool {
        let dx=p.x-arcCenter.x,dy=p.y-arcCenter.y
        let angle=atan2(dy,dx)*180/Double.pi
        return bounds.contains(p) && (25...65).contains(angle) && abs(hypot(dx,dy)-23.5)<=3.5
    }
    func updatePin(){
        guard togglePin != nil,let window else{return}
        let hover=hitsArc(convert(window.mouseLocationOutsideOfEventStream,from:nil))
        if hover != overPin {overPin=hover;needsDisplay=true}
    }
    override func draw(_ dirtyRect:NSRect){
        guard togglePin != nil else{return}
        let box=pinBox
        if !overPin {
            if pinned {
                NSColor(calibratedRed:1,green:0.77,blue:0.35,alpha:0.92).setFill()
                NSBezierPath(ovalIn:CGRect(x:box.midX-2,y:box.midY-2,width:4,height:4)).fill()
            }
            return
        }
        let shadow=NSShadow();shadow.shadowBlurRadius=1.5;shadow.shadowColor=NSColor.black;shadow.shadowOffset = .zero;shadow.set()
        let icon=NSImage(systemSymbolName:pinned ? "pin.fill":"pin",accessibilityDescription:nil)
        let config=NSImage.SymbolConfiguration(paletteColors:[.white])
        icon?.withSymbolConfiguration(config)?.draw(in:box)
    }
    weak var lens:NSWindow?
    var offset=CGPoint.zero
    var original=CGRect.zero
    var horizontal=0, vertical=0
    var resize:((CGRect)->Void)?
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool {true}
    override func mouseDown(with event:NSEvent){
        pinClick=togglePin != nil && hitsArc(convert(event.locationInWindow,from:nil))
        if pinClick {togglePin?();return}
        guard let lens else{return}
        let mouse=NSEvent.mouseLocation
        original=lens.frame
        horizontal=mouse.x-original.minX < 24 ? -1 : (original.maxX-mouse.x < 24 ? 1 : 0)
        vertical=mouse.y-original.minY < 24 ? -1 : (original.maxY-mouse.y < 24 ? 1 : 0)
        offset=CGPoint(x:mouse.x-lens.frame.minX,y:mouse.y-lens.frame.minY)
    }
    override func mouseDragged(with event:NSEvent){
        guard !pinClick else{return}
        let mouse=NSEvent.mouseLocation
        if horizontal != 0 && vertical != 0 {
            let dx=mouse.x-original.minX-offset.x,dy=mouse.y-original.minY-offset.y
            let width=max(160,original.width+CGFloat(horizontal)*dx)
            let height=max(144,original.height+CGFloat(vertical)*dy)
            resize?(CGRect(x:horizontal<0 ? original.maxX-width : original.minX,y:vertical<0 ? original.maxY-height : original.minY,width:width,height:height))
            return
        }
        lens?.setFrameOrigin(CGPoint(x:mouse.x-offset.x,y:mouse.y-offset.y))
    }
}
final class LensStreamOutput:NSObject,SCStreamOutput,SCStreamDelegate {
    var frame:((SCStream,CVPixelBuffer)->Void)?
    var stopped:((SCStream)->Void)?
    func stream(_ stream:SCStream,didOutputSampleBuffer sample:CMSampleBuffer,of type:SCStreamOutputType){
        guard type == .screen,let pixel=sample.imageBuffer,
              let info=(CMSampleBufferGetSampleAttachmentsArray(sample,createIfNecessary:false) as? [[SCStreamFrameInfo:Any]])?.first,
              info[.status] as? Int==SCFrameStatus.complete.rawValue else{return}
        frame?(stream,pixel)
    }
    func stream(_ stream:SCStream,didStopWithError error:Error){stopped?(stream)}
}
private final class TransportPanel:NSPanel {override var canBecomeKey:Bool {false};override var canBecomeMain:Bool {false}}
class KeyPanel:NSPanel {override var canBecomeKey:Bool {true}}
@MainActor class Lens:NSObject,NSApplicationDelegate {
    lazy var panel=KeyPanel(contentRect:NSRect(x:100,y:120,width:520,height:310),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    let img=NSImageView()
    let ink=InkView()
    let rim=CAShapeLayer()
    var strips=[NSPanel]()
    private let transport=TransportPanel(contentRect:NSRect(x:0,y:0,width:278,height:336),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    var transportAction="", transportToken="", pointsToken=""
    let pointsScroll=NSScrollView(), keywords=NSTextField(wrappingLabelWithString:""), exampleImage=NSImageView()
    var pointButtons=[NSButton](), selectedPoint=0
    var controls=[NSButton]()
    var transportProcess:Process?
    func setupTransport(){
        transport.isOpaque=false;transport.backgroundColor = .clear
        transport.isReleasedWhenClosed=false;transport.hidesOnDeactivate=false
        let container=NSView(frame:NSRect(x:0,y:0,width:278,height:336))
        container.wantsLayer=true;container.layer?.cornerRadius=12
        container.layer?.backgroundColor=NSColor(white:0.14,alpha:0.94).cgColor
        for (index,symbol) in ["play.fill","backward.end.fill","forward.end.fill","square.stack.3d.up.fill","speaker.wave.2.fill"].enumerated(){
            let button=NSButton(frame:NSRect(x:2,y:index==0 ? 286 : 286-39*index,width:44,height:index==0 ? 44 : 37))
            button.isBordered=false;button.imagePosition = .imageOnly
            button.image=NSImage(systemSymbolName:symbol,accessibilityDescription:nil) ?? NSImage(systemSymbolName:"square.stack",accessibilityDescription:nil)
            button.contentTintColor = .white;button.tag=index
            button.toolTip=["继续讲解","上一步：重讲上一代码块","跳过当前代码块","跳过当前页或函数","讲解静音"][index]
            if index==0 {
                button.wantsLayer=true;button.layer?.cornerRadius=10
                button.layer?.backgroundColor=NSColor(calibratedRed:0.96,green:0.81,blue:0.51,alpha:1).cgColor
                button.contentTintColor = .black
                button.symbolConfiguration=NSImage.SymbolConfiguration(pointSize:21,weight:.bold)
            }
            button.setAccessibilityLabel(button.toolTip)
            button.target=self;button.action=#selector(transportClick(_:))
            container.addSubview(button);controls.append(button)
        }
        let rateButton=NSButton(title:"1×",target:self,action:#selector(transportClick(_:)))
        rateButton.frame=NSRect(x:2,y:249,width:44,height:35)
        for button in controls.dropFirst() {button.frame.origin.y -= 39}
        rateButton.tag=5;rateButton.isBordered=false
        rateButton.font = .monospacedDigitSystemFont(ofSize:12,weight:.semibold)
        rateButton.contentTintColor = .white
        container.addSubview(rateButton);controls.append(rateButton)
        pointsScroll.frame=NSRect(x:52,y:184,width:220,height:145)
        pointsScroll.hasVerticalScroller=true;pointsScroll.drawsBackground=false
        keywords.frame=NSRect(x:58,y:138,width:208,height:42);keywords.font = .systemFont(ofSize:13)
        keywords.textColor = .white;keywords.maximumNumberOfLines=3
        exampleImage.frame=NSRect(x:52,y:7,width:220,height:128);exampleImage.imageScaling = .scaleProportionallyUpOrDown
        for view:NSView in [pointsScroll,keywords,exampleImage] {container.addSubview(view)}
        transport.contentView=container
        transport.level=panel.level;transport.collectionBehavior=panel.collectionBehavior
    }
    func positionTransport(){
        let r=panel.frame,screen=panel.screen?.visibleFrame ?? r
        let x=r.maxX+6+278<=screen.maxX ? r.maxX+6 : max(screen.minX,r.minX-284)
        transport.setFrameOrigin(CGPoint(x:x,y:max(screen.minY,min(r.midY-168,screen.maxY-336))))
    }
    func updateTransport(){
        guard !controls.isEmpty else{return}
        let data=try? Data(contentsOf:inbox.appendingPathComponent("voice-button.json"))
        let state=data.flatMap{try? JSONDecoder().decode([String:String].self,from:$0)}
        transportAction=state?["action"] ?? "";transportToken=state?["token"] ?? ""
        guard ["resume","pause","replay"].contains(transportAction),panel.isVisible else{
            if transport.parent != nil{panel.removeChildWindow(transport)}
            transport.orderOut(nil);return
        }
        if pointsToken != transportToken,
           let data=try? Data(contentsOf:inbox.appendingPathComponent("teaching-points.json")),
           let plan=try? JSONSerialization.jsonObject(with:data) as? [String:Any],
           plan["token"] as? String==transportToken,
           let points=plan["points"] as? [[String:Any]] {
            pointsToken=transportToken
            let selected=plan["selected"] as? Int
            selectedPoint=selected ?? 0
            let height=max(145,CGFloat(points.count)*27)
            let list=NSView(frame:NSRect(x:0,y:0,width:204,height:height))
            pointButtons=[]
            for (offset,point) in points.enumerated() {
                guard let index=point["index"] as? Int,let title=point["title"] as? String else{continue}
                let button=NSButton(frame:NSRect(x:2,y:height-CGFloat(offset+1)*27,width:200,height:26))
                button.isBordered=false;button.alignment = .left;button.imagePosition = .imageLeading
                button.image=NSImage(systemSymbolName:selected==index ? "circle.inset.filled":"circle",accessibilityDescription:nil)
                button.title=" "+title;button.font = .systemFont(ofSize:12,weight:selected==index ? .semibold:.regular)
                button.contentTintColor=selected==index ? .systemYellow:.white
                button.tag=index;button.target=self;button.action=#selector(jumpPoint(_:))
                button.toolTip="从这里重讲："+title;button.setAccessibilityLabel(button.toolTip)
                list.addSubview(button);pointButtons.append(button)
            }
            pointsScroll.documentView=list
            if let active=pointButtons.first(where:{$0.tag==selected}) {list.scrollToVisible(active.frame)}
            let media=plan["visual"] as? [String:Any]
            keywords.stringValue=(media?["keywords"] as? [String] ?? []).joined(separator:"  ·  ")
            exampleImage.image=nil
            if let path=media?["image"] as? String,path.hasPrefix("/") {exampleImage.image=NSImage(contentsOfFile:path)}
            exampleImage.setAccessibilityLabel(media?["alt"] as? String)
        }
        let rate=state?["rate"] ?? "1"
        controls[5].title=rate+"×"
        controls[5].toolTip="切换讲解倍速（当前 "+rate+" 倍）"
        controls[5].setAccessibilityLabel(controls[5].toolTip)
        let pause=transportAction=="pause"
        controls[0].image=NSImage(systemSymbolName:pause ? "pause.fill":"play.fill",accessibilityDescription:nil)
        controls[0].toolTip=pause ? "暂停讲解":(transportAction=="replay" ? "重讲当前块":"从当前句继续");controls[0].setAccessibilityLabel(controls[0].toolTip)
        controls[1].isEnabled=state?["back"]=="yes"
        controls[1].toolTip=controls[1].isEnabled ? "上一步：重讲上一代码块" : "已在第一个代码块"
        controls[1].setAccessibilityLabel(controls[1].toolTip)
        let muted=state?["muted"]=="yes"
        controls[4].image=NSImage(systemSymbolName:muted ? "speaker.slash.fill":"speaker.wave.2.fill",accessibilityDescription:nil)
        controls[4].toolTip=muted ? "取消讲解静音":"讲解静音";controls[4].setAccessibilityLabel(controls[4].toolTip)
        if !transport.isVisible && panel.isOnActiveSpace {
            positionTransport();panel.addChildWindow(transport,ordered:.above)
            transport.collectionBehavior=panel.collectionBehavior
        }
    }
    @objc func transportClick(_ button:NSButton){
        guard transportProcess?.isRunning != true,!transportToken.isEmpty,
              let path=Bundle.main.path(forResource:"voice_button",ofType:"py") else{return}
        let actions=[transportAction=="pause" ? "question":(transportAction=="replay" ? "jump":"resume"),"previous","skip_block","skip_page",controls[4].toolTip=="取消讲解静音" ? "unmute":"mute","cycle_rate"]
        let action=actions[button.tag]
        sendTransport(action,index:action=="jump" ? String(selectedPoint):"",path:path)
    }
    @objc func jumpPoint(_ button:NSButton){
        guard let path=Bundle.main.path(forResource:"voice_button",ofType:"py"),pointsToken==transportToken else{return}
        sendTransport("jump",index:String(button.tag),path:path)
    }
    func sendTransport(_ action:String,index:String,path:String){
        guard transportProcess?.isRunning != true else{return}
        let proc=Process();proc.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
        proc.arguments=["-B",path,action,transportToken,index];proc.standardOutput=FileHandle.nullDevice;proc.standardError=FileHandle.nullDevice
        transportProcess=proc;try? proc.run()
    }
    var pinned=true
    func togglePin(){
        pinned.toggle()
        for w in [panel,transport]+strips {w.level=pinned ? .floating : .normal}
        for w in strips {if let h=w.contentView as? DragStrip {h.pinned=pinned;h.needsDisplay=true}}
    }
    func edges(_ w:CGFloat,_ h:CGFloat)->[CGRect]{
        [CGRect(x:0,y:0,width:w,height:16),CGRect(x:0,y:h-16,width:w,height:16),CGRect(x:0,y:16,width:16,height:h-32),CGRect(x:w-16,y:16,width:16,height:h-32)]
    }
    func setFrame(_ r:CGRect){
        panel.setFrame(r,display:true)
        img.frame=CGRect(origin:.zero,size:r.size)
        rim.path=CGPath(roundedRect:img.frame.insetBy(dx:2,dy:2),cornerWidth:22,cornerHeight:22,transform:nil)
        for (strip,edge) in zip(strips,edges(r.width,r.height)){
            strip.setFrame(edge.offsetBy(dx:r.minX,dy:r.minY),display:true)
        }
        positionTransport()
        ink.boxes=[]
        revision += 1
    }
    let optics=Optics()
    let band:CGFloat=12
    var frozen:CIImage?
    var frozenFrame=CGRect.zero
    var lastRenderZoom:CGFloat=0
    var animation:Timer?
    var currentZoom:CGFloat=2
    var lessonTimer:Timer?
    var overviewOrigin:CGPoint?
    var lessonBusy=false
    let lessonSnapshot="last-teaching-frame.plist"
    struct SavedScene:Codable {let frame:CGRect;let raw:Data;let zoom:CGFloat}
    func restoreScene(){
        guard let bytes=try? Data(contentsOf:inbox.appendingPathComponent(lessonSnapshot)),
              let saved=try? PropertyListDecoder().decode(SavedScene.self,from:bytes),
              saved.frame.equalTo(panel.frame),saved.zoom==zoom,
              let source=CIImage(data:saved.raw) else{return}
        showScene(source,frame:saved.frame)
    }
    func showScene(_ source:CIImage,frame:CGRect){
        let density=source.extent.width/frame.width
        guard let pixels=optics.render(source,outer:source.extent,band:band*density,zoom:zoom) else{return}
        frozen=source;frozenFrame=frame;currentZoom=zoom;lastRenderZoom=zoom
        img.imageScaling = .scaleNone;img.image=NSImage(cgImage:pixels,size:frame.size)
    }
    var comparison:NSStackView?
    var contextZoom:CGFloat {
        let saved=(try? Data(contentsOf:inbox.appendingPathComponent("context-zoom.json"))).flatMap{try? JSONDecoder().decode(CGFloat.self,from:$0)}
        return saved ?? zoom
    }
    func clearComparison(){
        comparison?.removeFromSuperview();comparison=nil
        panel.ignoresMouseEvents=true
    }
    func showNeighbors(_ payload:String){
        guard let data=payload.data(using:.utf8),let panes=try? JSONDecoder().decode([[String:String]].self,from:data),panes.count==3,let glass=panel.contentView else{return}
        clearComparison()
        let origin=overviewOrigin ?? ((try? Data(contentsOf:inbox.appendingPathComponent("teaching-origin.json"))).flatMap{try? JSONDecoder().decode(CGPoint.self,from:$0)}) ?? panel.frame.origin
        setFrame(CGRect(origin:origin,size:CGSize(width:914,height:914)))
        let stack=NSStackView(frame:glass.bounds.insetBy(dx:16,dy:16))
        stack.orientation = .vertical;stack.spacing=7;stack.distribution = .fillEqually
        stack.autoresizingMask=[.width,.height]
        for pane in panes {
            let group=NSStackView();group.orientation = .vertical;group.alignment = .leading;group.spacing=3
            let label=NSTextField(labelWithString:pane["title"] ?? "");label.font = .boldSystemFont(ofSize:13)
            label.textColor = .white;label.drawsBackground=true;label.backgroundColor = .darkGray
            let scroll=NSScrollView();scroll.hasVerticalScroller=true;scroll.autohidesScrollers=true
            let text=NSTextView(frame:CGRect(x:0,y:0,width:stack.bounds.width,height:0))
            text.font = .monospacedSystemFont(ofSize:14,weight:.regular);text.textColor = .white
            text.backgroundColor=NSColor(calibratedWhite:0.12,alpha:1)
            text.isEditable=false;text.isVerticallyResizable=true;text.autoresizingMask=[.width]
            text.textContainer?.widthTracksTextView=true;text.string=pane["code"] ?? ""
            scroll.documentView=text;group.addArrangedSubview(label);group.addArrangedSubview(scroll)
            stack.addArrangedSubview(group)
            group.widthAnchor.constraint(equalTo:stack.widthAnchor).isActive=true
            scroll.widthAnchor.constraint(equalTo:group.widthAnchor).isActive=true
            text.scrollRangeToVisible(NSRange(location:0,length:0))
        }
        glass.addSubview(stack);comparison=stack;panel.ignoresMouseEvents=false
        glass.layoutSubtreeIfNeeded();panel.displayIfNeeded();status=panel.isVisible && panel.isOnActiveSpace ? "three definitions visible" : "three definitions prepared"
    }
    var lastDrawingTicket=""
    var presentationTicket=""
    var presentedImage:NSImage?
    var presentedRect=CGRect.zero
    var presentationExpiry=Date.distantPast
    var referenceCrop:CIImage?
    var annotatedCrop:CIImage?
    var frameSequence=0
    var sceneTarget:[Any]=[]
    var liveReadTicket=""
    var liveReadAt=Date.distantPast
    func originZero(_ image:CIImage)->CIImage{
        image.transformed(by:CGAffineTransform(translationX:-image.extent.minX,y:-image.extent.minY))
    }
    func rgba(_ image:CIImage)->[UInt8] {
        let r=image.extent.integral,w=Int(r.width),h=Int(r.height)
        var bytes=[UInt8](repeating:0,count:w*h*4)
        optics.context.render(image,toBitmap:&bytes,rowBytes:w*4,bounds:r,format:.RGBA8,colorSpace:CGColorSpace(name:CGColorSpace.sRGB))
        return bytes
    }
    var lastNativeFrame:CIImage?
    var lastNativeRect=CGRect.zero
    var nativeFrameAt=Date.distantPast
    var nativeFrameSequence=0
    var displayedNativeSequence = -1
    var liveTeaching=false
    func sendFrame(_ text:String,to path:String){
        guard path.hasPrefix("/tmp/docent-frame-"),path.hasSuffix("/read.sock") else{return}
        var address=sockaddr_un()
        guard path.utf8.count<MemoryLayout.size(ofValue:address.sun_path) else{return}
        address.sun_family=sa_family_t(AF_UNIX)
        let length=socklen_t(MemoryLayout<sockaddr_un>.size)
        address.sun_len=UInt8(length)
        withUnsafeMutableBytes(of:&address.sun_path){buffer in
            buffer.copyBytes(from:path.utf8)
        }
        let fd=socket(AF_UNIX,SOCK_STREAM,0)
        guard fd>=0 else{return};defer{close(fd)}
        var one:Int32=1
        setsockopt(fd,SOL_SOCKET,SO_NOSIGPIPE,&one,socklen_t(MemoryLayout.size(ofValue:one)))
        var timeout=timeval(tv_sec:3,tv_usec:0)
        setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,socklen_t(MemoryLayout.size(ofValue:timeout)))
        let connected=withUnsafePointer(to:&address){ptr in ptr.withMemoryRebound(to:sockaddr.self,capacity:1){Darwin.connect(fd,$0,length)}}
        guard connected==0 else{return}
        Data(text.utf8).withUnsafeBytes{buffer in
            var offset=0
            while offset<buffer.count,let start=buffer.baseAddress {
                let n=Darwin.write(fd,start.advanced(by:offset),buffer.count-offset)
                if n<=0{return};offset+=n
            }
        }
    }
    var consentPromptOpen=false
    var lensSharing:String {UserDefaults.standard.string(forKey:"CodeDocentLensSharing") ?? "unset"}
    func askForLensSharing(){
        guard lensSharing=="unset",!consentPromptOpen else{return}
        consentPromptOpen=true
        DispatchQueue.main.async { [self] in
            let alert=NSAlert()
            alert.messageText="允许 Code Docent 读取镜片内容？"
            alert.informativeText="讲解时，模型可按需读取镜片内已显示的最新实时画面和标注。只共享镜片清晰区，不共享整个桌面，不保存录像。你可以随时撤销。"
            alert.addButton(withTitle:"允许读取镜片");alert.addButton(withTitle:"不允许")
            let choice=alert.runModal()
            UserDefaults.standard.set(choice == .alertFirstButtonReturn ? "allowed":"denied",forKey:"CodeDocentLensSharing")
            consentPromptOpen=false
        }
    }
    func noFrame(_ reason:String)->String{
        let result:[String:Any]=["source":"none","matched":false,"reason":reason,"permission":CGPreflightScreenCaptureAccess(),"sharing":lensSharing,"capture_sequence":nativeFrameSequence]
        return String(decoding:(try? JSONSerialization.data(withJSONObject:result)) ?? Data(),as:UTF8.self)
    }
    func readLens(_ token:String,verifyOnly:Bool) async ->String{
        guard CGPreflightScreenCaptureAccess() else{return noFrame("Screen Recording permission not granted")}
        if lensSharing=="unset"{askForLensSharing();return noFrame("User consent required")}
        guard lensSharing=="allowed" else{return noFrame("Lens sharing denied or revoked")}
        guard screenStream != nil else{return noFrame("No active lens stream")}
        guard onDesktopTwo(),panel.isVisible,panel.isOnActiveSpace,panel.occlusionState.contains(.visible),
              panel.screen != nil,comparison==nil else{return noFrame("Lens is not showing the live scene on Desktop Two")}
        guard let screen=panel.screen else{return noFrame("Missing lens display")}
        let frame=panel.frame
        var matched=false,sourceKind="static",reason="No fresh capture",captureTime:Double=0
        if !CGPreflightScreenCaptureAccess(){reason="Screen Recording permission not granted to the renderer"}
        else if !token.isEmpty && (token != presentationTicket || !visiblePresentation()){reason="Presentation changed or expired"}
        else if let live=lastNativeFrame,lastNativeRect.equalTo(frame),Date().timeIntervalSince(nativeFrameAt)<0.75 {
                captureTime=nativeFrameAt.timeIntervalSince1970
                guard frame.equalTo(panel.frame),onDesktopTwo() else{return "Lens moved during capture"}
                if let ref=referenceCrop,let annotated=annotatedCrop,!token.isEmpty,token==presentationTicket,visiblePresentation() {
                    let original=originZero(ref),overlay=originZero(annotated)
                    guard live.extent.size==original.extent.size else{return "Capture scale changed"}
                    let a=rgba(original),b=rgba(live)
                    // Fail closed if a single pixel differs materially, including a changed editor line.
                    if zip(a,b).allSatisfy({abs(Int($0.0)-Int($0.1))<=3}) {
                        var composed=rgba(overlay)
                        for i in composed.indices {composed[i]=UInt8(clamping:Int(b[i])+Int(composed[i])-Int(a[i]))}
                        let size=live.extent.size
                        let combined=CIImage(bitmapData:Data(composed),bytesPerRow:Int(size.width)*4,size:size,format:.RGBA8,colorSpace:CGColorSpace(name:CGColorSpace.sRGB)!)
                        showScene(combined,frame:frame);panel.displayIfNeeded();CATransaction.flush()
                        presentedImage=img.image
                        matched=visiblePresentation();sourceKind="live";reason=matched ? "" : "Lens obscured"
                    }else{reason="Live lens pixels differ from the bound editor capture"}
                }else if token.isEmpty && displayedNativeSequence==nativeFrameSequence {
                    if let cg=optics.render(live,outer:live.extent,band:band*screen.backingScaleFactor,zoom:zoom){
                        img.image=NSImage(cgImage:cg,size:frame.size);panel.displayIfNeeded();sourceKind="live";reason=""
                    }
                }else{reason="Displayed lens is a static or unbound view"}
        }else{reason="No recent frame delivered by the existing renderer; no capture was requested"}
        if verifyOnly {
            let ok=matched && token==liveReadTicket && Date().timeIntervalSince(liveReadAt)<3
            liveReadTicket="";presentationTicket=""
            return ok ? "visible "+token : "No fresh matching live frame"
        }
        guard sourceKind=="live",let picture=img.image else{return noFrame(reason)}
        // Recompose the renderer's existing in-memory surface and ink, without sampling any window.
        let size=frame.size
        let output=NSImage(size:size,flipped:false){ rect in
            picture.draw(in:rect)
            if !self.ink.boxes.isEmpty {
                NSGraphicsContext.saveGraphicsState()
                let t=NSAffineTransform();t.translateX(by:0,yBy:size.height);t.scaleX(by:1,yBy:-1);t.concat()
                self.ink.draw(rect)
                NSGraphicsContext.restoreGraphicsState()
            }
            return true
        }
        var rect=CGRect(origin:.zero,size:size)
        guard let cg=output.cgImage(forProposedRect:&rect,context:nil,hints:nil) else{return noFrame("No composited lens image")}
        let inset=band*CGFloat(cg.width)/size.width
        guard let inner=cg.cropping(to:CGRect(x:inset,y:inset,width:CGFloat(cg.width)-2*inset,height:CGFloat(cg.height)-2*inset)),
              let png=NSBitmapImageRep(cgImage:inner).representation(using:.png,properties:[:]) else{return noFrame("Empty lens interior")}
        frameSequence+=1
        if matched{liveReadTicket=token;liveReadAt=Date()}
        let meta:[String:Any]=["ticket":token,"sequence":frameSequence,"capture_sequence":nativeFrameSequence,"source":sourceKind,"matched":matched,"reason":reason,"permission":CGPreflightScreenCaptureAccess(),"captured_at":captureTime,"read_at":Date().timeIntervalSince1970,"target":sceneTarget,"image":png.base64EncodedString(),"surface":"clear lens interior including visible annotations"]
        guard let data=try? JSONSerialization.data(withJSONObject:meta) else{return "Frame serialization failed"}
        return String(decoding:data,as:UTF8.self)
    }
    func visiblePresentation()->Bool {
        guard onDesktopTwo(),panel.isVisible,panel.isOnActiveSpace,panel.occlusionState.contains(.visible),
              !img.isHidden,img.window===panel,Date()<presentationExpiry,
              let expected=presentedImage,img.image===expected,panel.frame.equalTo(presentedRect),
              let windows=CGWindowListCopyWindowInfo(.optionOnScreenOnly,kCGNullWindowID) as? [[String:Any]],
              let primary=NSScreen.screens.first else{return false}
        let area=CGRect(x:panel.frame.minX+band,y:primary.frame.maxY-panel.frame.maxY+band,
                        width:panel.frame.width-2*band,height:panel.frame.height-2*band)
        for window in windows {
            if window[kCGWindowNumber as String] as? Int==panel.windowNumber{return true}
            if window[kCGWindowOwnerPID as String] as? Int32==ProcessInfo.processInfo.processIdentifier {continue}
            if let rect=window[kCGWindowBounds as String] as? NSDictionary,
               let frame=CGRect(dictionaryRepresentation:rect),frame.intersects(area),
               (window[kCGWindowAlpha as String] as? Double ?? 1)>0.02{return false}
        }
        return false
    }
    func commitScene(_ options:String,reply:URL,passive:Bool=false){
        func finish(_ text:String){try? Data(text.utf8).write(to:reply,options:.atomic);lessonBusy=false}
        guard let d=options.data(using:.utf8),let geometry=try? JSONSerialization.jsonObject(with:d) as? [String:Any],
              let ticket=geometry["ticket"] as? String,ticket.count==32,
              let expires=geometry["expires"] as? Double,expires>Date().timeIntervalSince1970,
              onDesktopTwo(),(!passive || (panel.isOnActiveSpace && panel.isVisible)),let bounds=geometry["bounds"] as? [CGFloat],let data=try? Data(contentsOf:inbox.appendingPathComponent(passive ? "source-cache-"+(geometry["sha256"] as? String ?? "")+".png" : "lesson.png")),
              SHA256.hash(data:data).map({String(format:"%02x",$0)}).joined()==geometry["sha256"] as? String,
              let source=CIImage(data:data) else{finish("Invalid teaching frame");return}
        liveTeaching = liveTeaching || (frozen==nil && nativeFrameSequence>0 && Date().timeIntervalSince(nativeFrameAt)<0.75)
        clearComparison()
        lastNativeFrame=nil;nativeFrameAt = .distantPast
        let baseURL=inbox.appendingPathComponent("teaching-origin.json")
        let saved=(try? Data(contentsOf:baseURL)).flatMap{try? JSONDecoder().decode(CGPoint.self,from:$0)}
        var origin=overviewOrigin ?? saved ?? panel.frame.origin
        if let loc=geometry["origin"] as? [CGFloat],loc.count==2,let main=NSScreen.screens.first {
            origin=CGPoint(x:loc[0],y:main.frame.maxY-loc[1]-914)
        }
        overviewOrigin=origin
        try? JSONEncoder().encode(origin).write(to:baseURL,options:.atomic)
        let base=CGRect(origin:origin,size:CGSize(width:914,height:914))
        let initialZoom=zoom
        let normalZoom=contextZoom
        let targetZoom=bounds.count==4 ? min(8,normalZoom*1.25) : normalZoom
        try? JSONEncoder().encode(normalZoom).write(to:inbox.appendingPathComponent("context-zoom.json"),options:.atomic)
        var target=base
        if bounds.count==4 {
            let mid=CGPoint(x:base.minX+bounds[0]+bounds[2]/2,y:base.maxY-bounds[1]-bounds[3]/2)
            let w=ceil(bounds[2]*targetZoom+16+2*band),h=ceil(bounds[3]*targetZoom+16+2*band)
            target=CGRect(x:round(mid.x-w/2),y:round(mid.y-h/2),width:w,height:h)
        }
        let start=panel.frame,begin=ProcessInfo.processInfo.systemUptime
        lessonBusy=true
        animation?.invalidate()
        func display(_ frame:CGRect){
            if !panel.frame.equalTo(frame){setFrame(frame)}
            let scale=source.extent.width/914
            let crop=frame.offsetBy(dx:-base.minX,dy:-base.minY).applying(CGAffineTransform(scaleX:scale,y:scale))
            let area=source.clampedToExtent().cropped(to:crop)
            showScene(area,frame:frame)
        }
        // Teaching updates never raise a hidden or inactive panel.
        func complete(){
            img.image=nil;zoom=targetZoom;display(target);panel.displayIfNeeded();CATransaction.flush()
            if passive,let boxes=geometry["boxes"] as? [[CGFloat]] {
                ink.boxes=boxes;ink.displayIfNeeded();CATransaction.flush()
            }
            let density=source.extent.width/914
            let crop=target.offsetBy(dx:-base.minX,dy:-base.minY).applying(CGAffineTransform(scaleX:density,y:density))
            if let raw=optics.context.pngRepresentation(of:source.clampedToExtent().cropped(to:crop),format:.RGBA8,colorSpace:CGColorSpace(name:CGColorSpace.sRGB)!) {
                try? PropertyListEncoder().encode(SavedScene(frame:target,raw:raw,zoom:zoom)).write(to:inbox.appendingPathComponent(lessonSnapshot),options:.atomic)
            }
            try? JSONEncoder().encode([target.minX,target.minY,target.width,target.height,zoom]).write(to:inbox.appendingPathComponent("placement.json"),options:.atomic)
            annotatedCrop=source.clampedToExtent().cropped(to:crop)
            referenceCrop=(geometry["reference"] as? String).flatMap{CIImage(contentsOf:URL(fileURLWithPath:$0))}?.clampedToExtent().cropped(to:crop)
            sceneTarget=geometry["target"] as? [Any] ?? []
            liveReadTicket=""
            lastDrawingTicket=ticket;presentationTicket=ticket;presentedRect=target;presentedImage=img.image
            presentationExpiry=Date(timeIntervalSince1970:expires)
            DispatchQueue.main.asyncAfter(deadline:.now()+0.06){[self] in
                if passive {
                    let visible=visiblePresentation()
                    let drawn=ink.drawnGeneration==ink.generation
                    finish((visible && drawn ? "visible " : (drawn ? "drawn " : "cached "))+(geometry["revision"] as? String ?? ""))
                } else {finish(visiblePresentation() ? "presented "+ticket : "Not visible")}
            }
        }
        if start.equalTo(target){complete();return}
        lessonTimer=Timer.scheduledTimer(withTimeInterval:1/60,repeats:true){timer in MainActor.assumeIsolated{
            let t=min(1,(ProcessInfo.processInfo.systemUptime-begin)/0.32)
            if t>=1 {timer.invalidate();complete();return}
            let a=t*t*(3-2*t)
            func mix(_ x:CGFloat,_ y:CGFloat)->CGFloat{x+(y-x)*a}
            self.zoom=mix(initialZoom,targetZoom)
            display(CGRect(x:mix(start.minX,target.minX),y:mix(start.minY,target.minY),width:mix(start.width,target.width),height:mix(start.height,target.height)))
        }}
    }
    func transition(to frame:CGRect){
        animation?.invalidate()
        let start=panel.frame, time=ProcessInfo.processInfo.systemUptime
        animation=Timer.scheduledTimer(withTimeInterval:1/60,repeats:true){[weak self] timer in
            MainActor.assumeIsolated{
                guard let self else{timer.invalidate();return}
                let t=min(1,(ProcessInfo.processInfo.systemUptime-time)/0.32)
                let a=t*t*(3-2*t)
                func mix(_ x:CGFloat,_ y:CGFloat)->CGFloat{x+(y-x)*a}
                self.setFrame(CGRect(x:mix(start.minX,frame.minX),y:mix(start.minY,frame.minY),width:mix(start.width,frame.width),height:mix(start.height,frame.height)))
                if t==1 {timer.invalidate()}
            }
        }
    }
    var status="", zoom=2.0
    var picks=[NSWindow](), region=CGRect.zero, display:CGDirectDisplayID=0, busy=false
    var filter:SCContentFilter?, revision=0
    // WindowServer space IDs survive renderer restarts within a login session.
    // Defer ordering windows until the designated desktop is actually active.
    func onDesktopTwo()->Bool {
        guard let lib=dlopen("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight",RTLD_LAZY) else{return false}
        defer{dlclose(lib)}
        guard let conn=dlsym(lib,"SLSMainConnectionID"),let list=dlsym(lib,"SLSCopyManagedDisplaySpaces") else{return false}
        let cid=unsafeBitCast(conn,to:(@convention(c)()->Int32).self)()
        let displays=unsafeBitCast(list,to:(@convention(c)(Int32)->Unmanaged<CFArray>).self)(cid).takeRetainedValue() as NSArray
        guard let display=displays.firstObject as? NSDictionary,let spaces=display["Spaces"] as? [NSDictionary] else{return false}
        let desktops=spaces.filter{($0["type"] as? Int)==0}
        guard desktops.count>=2,let target=desktops[1]["ManagedSpaceID"] as? NSNumber else{return false}
        return target==(display["Current Space"] as? NSDictionary)?["ManagedSpaceID"] as? NSNumber
    }
    func applicationDidFinishLaunching(_ n:Notification){
        if onDesktopTwo(){installWindows();return}
        Timer.scheduledTimer(withTimeInterval:0.15,repeats:true){[weak self] timer in MainActor.assumeIsolated{
            guard let self,self.onDesktopTwo() else{return}
            timer.invalidate();self.installWindows()
        }}
    }
    var geometrySave:DispatchWorkItem?
    @objc func rememberPlacement(){
        geometrySave?.cancel()
        let item=DispatchWorkItem { [weak self] in
            guard let self else{return}
            let r=self.panel.frame
            let value=[r.minX,r.minY,r.width,r.height,self.zoom]
            try? FileManager.default.createDirectory(at:self.inbox,withIntermediateDirectories:true)
            try? JSONEncoder().encode(value).write(to:self.inbox.appendingPathComponent("placement.json"),options:.atomic)
        }
        geometrySave=item
        DispatchQueue.main.asyncAfter(deadline:.now()+0.5,execute:item)
    }
    func installWindows(){
        panel.isOpaque=false;panel.backgroundColor = .clear;panel.hasShadow=true;panel.hidesOnDeactivate=false;panel.ignoresMouseEvents=true;panel.level = .floating;panel.isMovableByWindowBackground=true;panel.collectionBehavior=[.managed,.fullScreenNone];panel.isReleasedWhenClosed=false
        let glass=NSView(frame:NSRect(x:0,y:0,width:520,height:310));glass.wantsLayer=true
        glass.layer?.cornerRadius=24;glass.layer?.masksToBounds=true;glass.layer?.borderColor=NSColor.white.withAlphaComponent(0.56).cgColor;glass.layer?.borderWidth=1;panel.contentView=glass
        img.frame=glass.bounds
        img.imageScaling = .scaleNone
        img.imageFrameStyle = .none
        glass.addSubview(img)
        ink.frame=glass.bounds
        ink.autoresizingMask=[.width,.height]
        glass.addSubview(ink,positioned:.above,relativeTo:img)
        rim.path=CGPath(roundedRect:glass.bounds.insetBy(dx:2,dy:2),cornerWidth:22,cornerHeight:22,transform:nil)
        rim.fillColor=nil
        rim.strokeColor=NSColor.white.withAlphaComponent(0.16).cgColor
        rim.lineWidth=2
        glass.layer?.addSublayer(rim)
        let placement=inbox.appendingPathComponent("placement.json")
        if let data=try? Data(contentsOf:placement),let v=try? JSONDecoder().decode([CGFloat].self,from:data),v.count==5 {
            let saved=CGRect(x:v[0],y:v[1],width:v[2],height:v[3])
            if saved.width>=64,saved.height>=48,NSScreen.screens.contains(where:{$0.frame.intersects(saved)}) {
                setFrame(saved)
                zoom=min(8,max(1,v[4]));currentZoom=zoom
            }
        } else if let s=NSScreen.main {
            panel.setFrameOrigin(CGPoint(x:s.frame.midX-panel.frame.width/2,y:s.frame.midY-panel.frame.height/2))
        }
        for name in [NSWindow.didMoveNotification,NSWindow.didResizeNotification] {
            NotificationCenter.default.addObserver(self,selector:#selector(rememberPlacement),name:name,object:panel)
        }
        for rect in edges(panel.frame.width,panel.frame.height) {
            let strip=NSPanel(contentRect:rect.offsetBy(dx:panel.frame.minX,dy:panel.frame.minY),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
            strip.isOpaque=false
            strip.backgroundColor=NSColor.white.withAlphaComponent(0.012)
            strip.hasShadow=false
            strip.hidesOnDeactivate=false
            strip.collectionBehavior=panel.collectionBehavior
            strip.level=panel.level
            let handle=DragStrip(frame:NSRect(origin:.zero,size:rect.size))
            handle.resize={ [weak self] r in self?.setFrame(r) };strips.append(strip)
            if rect.minY>0 && rect.height==16 {handle.togglePin={ [weak self] in self?.togglePin() }}
            handle.lens=panel
            strip.contentView=handle
            panel.addChildWindow(strip,ordered:.above)
            strip.collectionBehavior=panel.collectionBehavior
            strip.orderFrontRegardless()
        }
        setupTransport()
        requestedLive=FileManager.default.fileExists(atPath:inbox.appendingPathComponent("live-request").path)
        restoreScene()
        panel.orderFrontRegardless()
        DistributedNotificationCenter.default().addObserver(self,selector:#selector(command(_:)),name:control,object:nil)
        Timer.scheduledTimer(withTimeInterval:1/30,repeats:true){[weak self] _ in Task { @MainActor in await self?.refresh() }}
        Timer.scheduledTimer(withTimeInterval:0.15,repeats:true){[weak self] _ in MainActor.assumeIsolated{self?.receive()}}
        if !CGPreflightScreenCaptureAccess(){status="框选时需授权屏幕录制"}
    }
    let inbox=FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/TeachingLens")
    var lastSourceRevision=""
    func refreshSourceSurface(){
        guard panel.isVisible,panel.isOnActiveSpace,onDesktopTwo(),
              let data=try? Data(contentsOf:inbox.appendingPathComponent("source-surface.json")),
              var packet=try? JSONSerialization.jsonObject(with:data) as? [String:Any],
              let revision=packet["revision"] as? String,revision != lastSourceRevision else{return}
        packet["expires"]=Date().timeIntervalSince1970+12
        guard let bytes=try? JSONSerialization.data(withJSONObject:packet),
              let options=String(data:bytes,encoding:.utf8) else{return}
        lastSourceRevision=revision
        commitScene(options,reply:inbox.appendingPathComponent("source-view-receipt"),passive:true)
    }
    func receive(){
        updateTransport()
        for w in strips {(w.contentView as? DragStrip)?.updatePin()}
        guard !lessonBusy else{return}
        refreshSourceSurface()
        guard !lessonBusy else{return}
        if !presentationTicket.isEmpty && !visiblePresentation(){presentationTicket="";liveReadTicket=""}
        let fm=FileManager.default
        guard let files=try? fm.contentsOfDirectory(at:inbox,includingPropertiesForKeys:nil) else{return}
        for file in files.filter({$0.pathExtension=="request"}).sorted(by:{$0.path<$1.path}) {
            guard let data=try? Data(contentsOf:file),let args=try? JSONDecoder().decode([String].self,from:data) else{continue}

            if (args.first=="lesson_verify" && args.count==2) || (args.first=="lesson_read" && args.count==3){
                try? fm.removeItem(at:file);lessonBusy=true
                Task { @MainActor in
                    let reply=await readLens(args[1],verifyOnly:args[0]=="lesson_verify")
                    if args[0]=="lesson_read"{sendFrame(reply,to:args[2])}
                    else{try? Data(reply.utf8).write(to:file.deletingPathExtension().appendingPathExtension("reply"),options:.atomic)}
                    lessonBusy=false
                }
                return
            }
            if args.first=="lens_status" {
                let meta:[String:Any]=["permission":CGPreflightScreenCaptureAccess(),"active_desktop_two":onDesktopTwo(),"periodic_capture_active":screenStream != nil,"capture_sequence":nativeFrameSequence,"last_frame_unix":nativeFrameSequence>0 ? nativeFrameAt.timeIntervalSince1970 : 0,"display_source":screenStream != nil && displayedNativeSequence==nativeFrameSequence ? "live" : (frozen==nil ? "empty":"bound"),"sharing":lensSharing,"scstream_active":screenStream != nil,"requested_live":requestedLive,"bundle":Bundle.main.bundleIdentifier ?? "","model_subscription":false]
                if let bytes=try? JSONSerialization.data(withJSONObject:meta){try? bytes.write(to:file.deletingPathExtension().appendingPathExtension("reply"),options:.atomic)}
                try? fm.removeItem(at:file);continue
            }
            if args.first != "probe"{presentationTicket=""}
            if args.first=="lesson_image",args.count==2 {
                try? fm.removeItem(at:file)
                commitScene(args[1],reply:file.deletingPathExtension().appendingPathExtension("reply"))
                return
            }
            command(Notification(name:control,userInfo:["args":args]))
            var result=status
            if args.first=="region" && !CGPreflightScreenCaptureAccess(){result += " · 需要屏幕录制权限";status=result}
            if args.first=="probe",let view=panel.contentView,let rep=view.bitmapImageRepForCachingDisplay(in:view.bounds){
                view.cacheDisplay(in:view.bounds,to:rep)
                let buttons:[NSWindow.ButtonType]=[.closeButton,.miniaturizeButton,.zoomButton]
                let center=NSPoint(x:panel.frame.midX,y:panel.frame.midY)
                let hit=NSWindow.windowNumber(at:center,belowWindowWithWindowNumber:0)
                let rimHit=NSWindow.windowNumber(at:NSPoint(x:center.x,y:panel.frame.maxY-6),belowWindowWithWindowNumber:0)
                let strips=(panel.childWindows ?? []).map{$0.windowNumber}
                result="zoom=\(zoom) comparison=\(comparison?.arrangedSubviews.count ?? 0) pinHover=\(self.strips.contains{($0.contentView as? DragStrip)?.overPin==true}) stripLevels=\(self.strips.map{$0.level.rawValue}) collection=\(panel.collectionBehavior.rawValue) stripFlags=\(self.strips.map{$0.collectionBehavior.rawValue}) stripsMatch=\(self.strips.allSatisfy{$0.collectionBehavior==panel.collectionBehavior}) allSpaces=\(panel.collectionBehavior.contains(.canJoinAllSpaces)) moveToActive=\(panel.collectionBehavior.contains(.moveToActiveSpace)) fullScreenAux=\(panel.collectionBehavior.contains(.fullScreenAuxiliary)) centerHitsLens=\(hit==panel.windowNumber || strips.contains(hit)) rimHitsStrip=\(strips.contains(rimHit)) screen=\(panel.screen?.frame ?? .zero) frame=\(panel.frame) activeSpace=\(panel.isOnActiveSpace) occlusionVisible=\(panel.occlusionState.contains(.visible)) layer=\(panel.level.rawValue) clickThrough=\(panel.ignoresMouseEvents) captureAllowed=\(CGPreflightScreenCaptureAccess()) systemButtons=\(buttons.compactMap {panel.standardWindowButton($0)}.count) visible=\(panel.isVisible) children=\(view.subviews.map { String(describing:type(of:$0)) }) center alpha " + String(Double(rep.colorAt(x:rep.pixelsWide/2,y:rep.pixelsHigh/2)?.alphaComponent ?? -1))
            }
            try? Data(result.utf8).write(to:file.deletingPathExtension().appendingPathExtension("reply"),options:.atomic)
            try? fm.removeItem(at:file)
        }
    }
    @objc func changed(){revision += 1;rememberPlacement();status=String(format:"%.2f×",zoom)}
    @objc func command(_ n:Notification){presentationTicket="";guard let a=n.userInfo?["args"] as? [String],let op=a.first else{return}
        switch op {
        case "lesson_neighbors":if a.count==2 {showNeighbors(a[1])}
        case "transport_status":
            let hit=controls.allSatisfy{b in guard let v=transport.contentView else{return false};return v.hitTest(CGPoint(x:b.frame.midX,y:b.frame.midY))===b}
            status="action=\(transportAction) visible=\(transport.isVisible) child=\(transport.parent===panel) hits=\(hit) controls=\(controls.count) points=\(pointButtons.count) picture=\(exampleImage.image != nil) active=\(transport.isOnActiveSpace)"
        case "confirm_ink":
            status="Ink unavailable"
            guard a.count==3, lastDrawingTicket==a[2], presentedImage != nil, img.image===presentedImage, panel.frame.equalTo(presentedRect), let requested=a[1].data(using:.utf8),
                  let expected=try? JSONDecoder().decode([[CGFloat]].self,from:requested),
                  ink.boxes==expected, !expected.isEmpty, onDesktopTwo(), panel.isVisible, panel.isOnActiveSpace,
                  ink.window===panel, !ink.isHidden else{return}
            ink.needsDisplay=true;ink.displayIfNeeded();CATransaction.flush()
            if ink.drawnGeneration==ink.generation {status="drawn"}
        case "annotate":
            guard a.count==2,let data=a[1].data(using:.utf8),let boxes=try? JSONDecoder().decode([[CGFloat]].self,from:data) else{return}
            ink.boxes=boxes
            status="已标注 "+String(boxes.count)+" 处"
        case "space_mode":
            guard a.count==2,["current","all"].contains(a[1]) else{return}
            let behavior:NSWindow.CollectionBehavior = a[1]=="all" ? [.canJoinAllSpaces,.fullScreenAuxiliary] : [.managed,.fullScreenNone]
            for w in [panel,transport]+strips+picks {w.collectionBehavior=behavior}
            status="mode="+a[1]+" flags="+String(panel.collectionBehavior.rawValue)+" components="+String(([panel]+strips+picks).filter{$0.collectionBehavior==behavior}.count)
        case "snapshot":
            liveTeaching=false
            img.imageScaling = .scaleNone
            ink.boxes=[]
            let path=inbox.appendingPathComponent("snapshot.png")
            if let data=try? Data(contentsOf:path),let source=CIImage(data:data) {
                frozen=source;frozenFrame=panel.frame;lastRenderZoom=0
                try? FileManager.default.removeItem(at:path)
                status="已显示静态局部"
            }
        case "hide","close":
            clearComparison()
            frozen=nil;img.image=nil;ink.boxes=[]
            picks.forEach{$0.orderOut(nil)}
            picks=[]
            panel.orderOut(nil)
            status="已隐藏"
            if op=="close" {status="已关闭";DispatchQueue.main.async {app.terminate(nil)}}
        case "show":
            if !panel.isVisible {panel.orderFrontRegardless()}
            let pulse=CABasicAnimation(keyPath:"borderWidth")
            pulse.fromValue=5
            pulse.toValue=1
            pulse.duration=1.8
            panel.contentView?.layer?.add(pulse,forKey:"locate")
            status="已显示"
        case "note":status="镜片文字显示已关闭"
        case "zoom":if a.count==2,let v=Double(a[1]),(1...8).contains(v){zoom=v;try? JSONEncoder().encode(v).write(to:inbox.appendingPathComponent("context-zoom.json"),options:.atomic);changed()}
        case "lens_access":
            if a.count==2,a[1]=="revoke" {
                UserDefaults.standard.set("revoked",forKey:"CodeDocentLensSharing");liveReadTicket="";status="revoked"
            } else if a.count==2,a[1]=="request" {
                if lensSharing != "allowed" && !consentPromptOpen {UserDefaults.standard.removeObject(forKey:"CodeDocentLensSharing");askForLensSharing()}
                status=lensSharing=="allowed" ? "allowed":"awaiting user decision"
            }
        case "request_live":requestLive()
        case "select":pick()
        case "frame","region":
            let v=a.dropFirst().compactMap(Double.init);guard v.count==4,v.allSatisfy({$0.isFinite}),let primary=NSScreen.screens.first else{return}
            let r=CGRect(x:v[0],y:primary.frame.maxY-v[1]-v[3],width:v[2],height:v[3])
            status="区域超出单个显示器范围"
            if let s=NSScreen.screens.first(where:{$0.frame.contains(r)}),r.width>=4,r.height>=4 {if op=="frame" {guard r.width>=64,r.height>=48 else{return};transition(to:r.insetBy(dx:-band,dy:-band));status="内框已定位";return};lock(r.offsetBy(dx:-s.frame.minX,dy:-s.frame.minY),s)}
        default:break
        }
    }
    @objc func pick(){
        guard picks.isEmpty else{return}
        guard CGPreflightScreenCaptureAccess() else {
            status="授权后退出并重开";return
        }
        panel.orderOut(nil)
        for s in NSScreen.screens {
            let w=KeyPanel(contentRect:s.frame,styleMask:.borderless,backing:.buffered,defer:false);w.isReleasedWhenClosed=false;w.isOpaque=false;w.backgroundColor = .clear;w.level = .screenSaver;w.collectionBehavior=[.managed,.fullScreenNone]
            let p=Picker(frame:NSRect(origin:.zero,size:s.frame.size));p.finish={ [weak self] r in guard let self else{return};self.picks.forEach{$0.orderOut(nil)};self.picks=[];if let r{self.lock(r,s)};self.panel.orderFrontRegardless()}
            w.contentView=p;picks.append(w);w.makeKeyAndOrderFront(nil);w.makeFirstResponder(p)
        }

    }
    func lock(_ r:CGRect,_ s:NSScreen){guard let id=s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else{return};display=id.uint32Value;region=r;filter=nil;revision += 1;transition(to:r.offsetBy(dx:s.frame.minX,dy:s.frame.minY).insetBy(dx:-band,dy:-band));status="已锁定区域"}

    var screenStream:SCStream?
    let streamOutput=LensStreamOutput()
    var startingStream=false
    var requestedLive=false
    var streamRect=CGRect.zero
    var nextStart=Date.distantPast
    func requestLive(){
        requestedLive=true
        try? Data().write(to:inbox.appendingPathComponent("live-request"),options:.atomic)
        if !CGPreflightScreenCaptureAccess() {
            DispatchQueue.global().async {
                let granted=CGRequestScreenCaptureAccess()
                if !granted {DispatchQueue.main.async {
                    if let url=URL(string:"x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"){NSWorkspace.shared.open(url)}
                }}
            }
        }
        status="已请求镜片实时录制"
    }
    func maintainStream() async{
        guard !startingStream else{return}
        startingStream=true;defer{startingStream=false}
        let rect=panel.frame
        if let stream=screenStream {
            if streamRect.equalTo(rect),panel.isVisible,panel.isOnActiveSpace,CGPreflightScreenCaptureAccess() {return}
            screenStream=nil;try? await stream.stopCapture()
        }
        guard panel.isVisible,panel.isOnActiveSpace,CGPreflightScreenCaptureAccess(),Date()>=nextStart,
              let screen=panel.screen,screen.frame.contains(rect),let display=(screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value else{return}
        nextStart=Date().addingTimeInterval(1)
        do{
            let content=try await SCShareableContent.excludingDesktopWindows(false,onScreenWindowsOnly:true)
            guard let own=content.applications.first(where:{$0.processID==ProcessInfo.processInfo.processIdentifier}),let monitor=content.displays.first(where:{$0.displayID==display}) else{return}
            let config=SCStreamConfiguration()
            config.sourceRect=CGRect(x:rect.minX-screen.frame.minX,y:screen.frame.maxY-rect.maxY,width:rect.width,height:rect.height)
            config.width=Int(rect.width*screen.backingScaleFactor);config.height=Int(rect.height*screen.backingScaleFactor)
            config.minimumFrameInterval=CMTime(value:1,timescale:12);config.showsCursor=false;config.capturesAudio=false
            let filter=SCContentFilter(display:monitor,excludingApplications:[own],exceptingWindows:[])
            let stream=SCStream(filter:filter,configuration:config,delegate:streamOutput)
            streamOutput.frame={ [weak self] stream,pixel in MainActor.assumeIsolated{
                guard let self,self.screenStream===stream,self.panel.frame.equalTo(rect),self.panel.isOnActiveSpace else{return}
                let live=CIImage(cvPixelBuffer:pixel)
                self.lastNativeFrame=live;self.lastNativeRect=rect;self.nativeFrameAt=Date();self.nativeFrameSequence+=1
                if self.comparison==nil && !self.lessonBusy && self.presentationTicket.isEmpty{
                    self.showScene(live,frame:rect)
                    self.displayedNativeSequence=self.nativeFrameSequence
                    self.liveTeaching=true
                }
            }}
            streamOutput.stopped={ [weak self] stream in DispatchQueue.main.async {if self?.screenStream===stream {self?.screenStream=nil}}}
            try stream.addStreamOutput(streamOutput,type:.screen,sampleHandlerQueue:.main)
            screenStream=stream;streamRect=rect
            try await stream.startCapture()
        }catch{screenStream=nil;status="实时流启动失败"}
    }
    func refresh() async {
        if requestedLive {await maintainStream();return}
        if lessonBusy || comparison != nil{return}
        if let source=frozen,!liveTeaching {
            if panel.frame != frozenFrame {frozen=nil;img.image=nil;ink.boxes=[]}
            else {
                currentZoom += (zoom-currentZoom)*0.26
                if abs(zoom-currentZoom)<0.001 {currentZoom=zoom}
                if lastRenderZoom != currentZoom, let pixels=optics.render(source,outer:source.extent,band:band*source.extent.width/panel.frame.width,zoom:currentZoom){
                    img.image=NSImage(cgImage:pixels,size:panel.frame.size)
                    lastRenderZoom=currentZoom
                }
                return
            }
        }
        img.image=nil

    }
}
MainActor.assumeIsolated {
let delegate=Lens()
app.setActivationPolicy(.accessory);app.delegate=delegate;app.run()
withExtendedLifetime(delegate) {} }
