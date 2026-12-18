import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

func drawIcon(size: Int, to path: String) {
    let cs = CGColorSpaceCreateDeviceRGB()
    guard let ctx = CGContext(
        data: nil,
        width: size,
        height: size,
        bitsPerComponent: 8,
        bytesPerRow: size * 4,
        space: cs,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else { return }

    let s = CGFloat(size) / 108.0
    ctx.translateBy(x: 0, y: CGFloat(size))
    ctx.scaleBy(x: s, y: -s)

    func col(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor {
        CGColor(colorSpace: cs, components: [r / 255, g / 255, b / 255, a])!
    }

    // Background linear gradient
    if let bgGrad = CGGradient(
        colorsSpace: cs,
        colors: [col(5, 14, 24), col(11, 34, 54), col(15, 61, 82)] as CFArray,
        locations: [0, 0.5, 1]
    ) {
        ctx.drawLinearGradient(bgGrad, start: CGPoint(x: 0, y: 0), end: CGPoint(x: 108, y: 108), options: [])
    }

    // Ambient center glow
    if let glow = CGGradient(
        colorsSpace: cs,
        colors: [col(79, 247, 200, 0.22), col(5, 14, 24, 0)] as CFArray,
        locations: [0, 1]
    ) {
        ctx.drawRadialGradient(glow, startCenter: CGPoint(x: 54, y: 50), startRadius: 0,
                               endCenter: CGPoint(x: 54, y: 50), endRadius: 52, options: [])
    }

    // Panoramic 2:1 C3 screen body
    let rect = CGRect(x: 16, y: 31, width: 76, height: 40)
    let screenPath = CGPath(roundedRect: rect, cornerWidth: 8, cornerHeight: 8, transform: nil)
    ctx.saveGState()
    ctx.addPath(screenPath)
    ctx.setFillColor(col(7, 21, 35))
    ctx.fillPath()
    ctx.restoreGState()

    // Glass glare + clipped lane path
    ctx.saveGState()
    ctx.addPath(screenPath)
    ctx.clip()

    ctx.setFillColor(col(255, 255, 255, 0.08))
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 16, y: 31))
    ctx.addLine(to: CGPoint(x: 55, y: 31))
    ctx.addLine(to: CGPoint(x: 38, y: 71))
    ctx.addLine(to: CGPoint(x: 16, y: 71))
    ctx.closePath()
    ctx.fillPath()

    // Glowing drive ribbon
    ctx.saveGState()
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 41, y: 69))
    ctx.addLine(to: CGPoint(x: 51.2, y: 42))
    ctx.addLine(to: CGPoint(x: 56.8, y: 42))
    ctx.addLine(to: CGPoint(x: 67, y: 69))
    ctx.closePath()
    ctx.clip()
    if let pathGrad = CGGradient(
        colorsSpace: cs,
        colors: [col(56, 189, 248, 0.25), col(79, 247, 200, 0.85), col(90, 250, 208, 1.0)] as CFArray,
        locations: [0, 0.55, 1]
    ) {
        ctx.drawLinearGradient(pathGrad, start: CGPoint(x: 54, y: 42), end: CGPoint(x: 54, y: 69), options: [])
    }
    ctx.restoreGState()

    // Lane rails
    ctx.setStrokeColor(col(221, 248, 255, 0.82))
    ctx.setLineWidth(2.6)
    ctx.setLineCap(.round)
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 30, y: 67))
    ctx.addLine(to: CGPoint(x: 45.5, y: 43))
    ctx.move(to: CGPoint(x: 78, y: 67))
    ctx.addLine(to: CGPoint(x: 62.5, y: 43))
    ctx.strokePath()

    // Lead chevron
    ctx.setFillColor(col(106, 252, 224))
    ctx.beginPath()
    ctx.move(to: CGPoint(x: 54, y: 36.2))
    ctx.addLine(to: CGPoint(x: 58.2, y: 40.6))
    ctx.addLine(to: CGPoint(x: 54, y: 39.2))
    ctx.addLine(to: CGPoint(x: 49.8, y: 40.6))
    ctx.closePath()
    ctx.fillPath()
    ctx.restoreGState()

    // Gradient bezel stroke
    ctx.saveGState()
    ctx.addPath(screenPath)
    ctx.setLineWidth(3.4)
    ctx.replacePathWithStrokedPath()
    ctx.clip()
    if let strokeGrad = CGGradient(
        colorsSpace: cs,
        colors: [col(85, 250, 208), col(34, 211, 238), col(56, 189, 248)] as CFArray,
        locations: [0, 0.5, 1]
    ) {
        ctx.drawLinearGradient(strokeGrad, start: CGPoint(x: 16, y: 31), end: CGPoint(x: 92, y: 71), options: [])
    }
    ctx.restoreGState()

    // Floating stand bar
    let barPath = CGPath(roundedRect: CGRect(x: 40, y: 77.5, width: 28, height: 3.6), cornerWidth: 1.8, cornerHeight: 1.8, transform: nil)
    ctx.saveGState()
    ctx.addPath(barPath)
    ctx.clip()
    if let barGrad = CGGradient(colorsSpace: cs, colors: [col(85, 250, 208), col(56, 189, 248)] as CFArray, locations: [0, 1]) {
        ctx.drawLinearGradient(barGrad, start: CGPoint(x: 40, y: 79), end: CGPoint(x: 68, y: 79), options: [])
    }
    ctx.restoreGState()

    // Wireless waves
    ctx.setLineCap(.round)
    ctx.setLineWidth(2.6)
    ctx.setStrokeColor(col(85, 250, 208))
    ctx.addArc(center: CGPoint(x: 79, y: 29), radius: 7.5, startAngle: -.pi * 0.78, endAngle: -.pi * 0.22, clockwise: false)
    ctx.strokePath()
    ctx.setStrokeColor(col(56, 189, 248, 0.75))
    ctx.addArc(center: CGPoint(x: 79, y: 29), radius: 13.0, startAngle: -.pi * 0.78, endAngle: -.pi * 0.22, clockwise: false)
    ctx.strokePath()

    guard let img = ctx.makeImage() else { return }
    let url = URL(fileURLWithPath: path)
    if let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) {
        CGImageDestinationAddImage(dest, img, nil)
        CGImageDestinationFinalize(dest)
    }
}

let outDir = CommandLine.arguments[1]
let specs: [(String, Int)] = [
    ("AppIcon60x60@2x.png", 120),
    ("AppIcon60x60@3x.png", 180),
    ("AppIcon76x76@2x.png", 152),
    ("AppIcon83.5x83.5@2x.png", 167),
    ("AppIcon1024x1024.png", 1024),
]
for (name, px) in specs {
    drawIcon(size: px, to: "\(outDir)/\(name)")
}
