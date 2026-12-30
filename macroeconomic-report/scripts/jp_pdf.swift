// Offline macOS fallback for unextractable official PDF fonts and image-only Rengo summaries.
import Foundation
import PDFKit
import Vision

let data = FileHandle.standardInput.readDataToEndOfFile()
guard let pdf = PDFDocument(data: data), !pdf.isLocked, pdf.pageCount <= 150 else { exit(2) }
if CommandLine.arguments.last == "scan" {
    guard let image = pdf.page(at: 0)?.thumbnail(of: NSSize(width: 1850, height: 2600), for: .mediaBox)
        .cgImage(forProposedRect: nil, context: nil, hints: nil) else { exit(2) }
    let request = VNRecognizeTextRequest()
    request.recognitionLanguages = ["ja-JP", "en-US"]
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    do {
        try VNImageRequestHandler(cgImage: image).perform([request])
    } catch {
        exit(2)
    }
    for result in request.results ?? [] {
        if let line = result.topCandidates(1).first { print(line.string) }
    }
} else if let limit = Int(CommandLine.arguments.last ?? "") {
    for i in 0..<min(limit, pdf.pageCount) {
        print(pdf.page(at: i)?.string ?? "")
    }
}
