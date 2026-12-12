// Draws an SVG into a square PNG with AppKit (macOS 14+ reads SVG): swift render_icon.swift <in.svg> <out.png> <size>
// stage_bundle.py --release uses it for the icon's 1024-pixel size, from the locked vector (letitedit_icon.svg).
import AppKit
let a = CommandLine.arguments
guard a.count == 4, let n = Int(a[3]), let img = NSImage(contentsOfFile: a[1]) else {
  FileHandle.standardError.write("render_icon: usage <in.svg> <out.png> <size>\n".data(using: .utf8)!); exit(1)
}
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n, bitsPerSample: 8, samplesPerPixel: 4,
                           hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
rep.size = NSSize(width: n, height: n)
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
NSGraphicsContext.current?.imageInterpolation = .high
img.draw(in: NSRect(x: 0, y: 0, width: n, height: n))
NSGraphicsContext.restoreGraphicsState()
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: a[2]))
