// Turns numbered PNG frames into an H.264 MP4: swift clip.swift FOLDER OUT.mp4 FPS
import AVFoundation
import ImageIO

let folder = CommandLine.arguments[1], out = URL(fileURLWithPath: CommandLine.arguments[2]), fps = Int32(CommandLine.arguments[3])!
let names = try FileManager.default.contentsOfDirectory(atPath: folder).filter { $0.hasSuffix(".png") }.sorted()
func image(_ name: String) -> CGImage {
    CGImageSourceCreateImageAtIndex(CGImageSourceCreateWithURL(URL(fileURLWithPath: "\(folder)/\(name)") as CFURL, nil)!, 0, nil)!
}
let first = image(names[0]), wide = first.width, high = first.height
try? FileManager.default.removeItem(at: out)
let writer = try AVAssetWriter(outputURL: out, fileType: .mp4)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: wide, AVVideoHeightKey: high,
    AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 4_000_000, AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel],
])
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA, kCVPixelBufferWidthKey as String: wide, kCVPixelBufferHeightKey as String: high,
])
writer.add(input)
guard writer.startWriting() else { fatalError("\(writer.error!)") }
writer.startSession(atSourceTime: .zero)
for (i, name) in names.enumerated() {
    while !input.isReadyForMoreMediaData { usleep(2000) }
    var made: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &made)
    let buffer = made!
    CVPixelBufferLockBaseAddress(buffer, [])
    let canvas = CGContext(data: CVPixelBufferGetBaseAddress(buffer), width: wide, height: high, bitsPerComponent: 8,
                           bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: CGColorSpace(name: CGColorSpace.sRGB)!,
                           bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
    canvas.draw(image(name), in: CGRect(x: 0, y: 0, width: wide, height: high))
    CVPixelBufferUnlockBaseAddress(buffer, [])
    adaptor.append(buffer, withPresentationTime: CMTime(value: Int64(i), timescale: fps))
}
writer.endSession(atSourceTime: CMTime(value: Int64(names.count), timescale: fps))
input.markAsFinished()
let done = DispatchSemaphore(value: 0)
writer.finishWriting { done.signal() }
done.wait()
if writer.status != .completed { fatalError("\(writer.error!)") }
