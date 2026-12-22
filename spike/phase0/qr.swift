// Usage: swift qr.swift <text> <out.png>
import AppKit
import CoreImage
let f = CIFilter(name: "CIQRCodeGenerator")!
f.setValue(Data(CommandLine.arguments[1].utf8), forKey: "inputMessage")
let img = f.outputImage!.transformed(by: CGAffineTransform(scaleX: 8, y: 8))
let rep = NSBitmapImageRep(ciImage: img)
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
