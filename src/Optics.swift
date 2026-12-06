import Cocoa
import CoreImage

struct Optics {
    let context = CIContext(options:[.cacheIntermediates:false])
    let kernel = CIWarpKernel(source:"""
        kernel vec2 lens(vec2 center, vec2 halfSize, float band, float zoom) {
            vec2 p = destCoord();
            vec2 d = p - center;
            vec2 t = clamp((abs(d) - halfSize) / band, 0.0, 1.0);
            vec2 w = 1.0 - t*t*(3.0-2.0*t);
            return p + d * ((1.0/zoom-1.0)*w.x*w.y);
        }
        """)!
    func render(_ input:CIImage, outer:CGRect, band:CGFloat, zoom:CGFloat)->CGImage? {
        let center=CIVector(x:outer.midX,y:outer.midY)
        let half=CIVector(x:outer.width/2-band,y:outer.height/2-band)
        guard let result=kernel.apply(extent:outer,roiCallback:{_,_ in outer},image:input,arguments:[center,half,band,zoom]) else{return nil}
        return context.createCGImage(result,from:outer)
    }
}
