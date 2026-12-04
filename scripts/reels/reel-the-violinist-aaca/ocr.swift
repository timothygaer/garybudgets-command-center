import Foundation
import Vision
import AppKit
for path in CommandLine.arguments.dropFirst() {
 let url = URL(fileURLWithPath:path)
 let request = VNRecognizeTextRequest()
 request.recognitionLevel = .accurate
 request.usesLanguageCorrection = false
 do {
  try VNImageRequestHandler(url:url,options:[:]).perform([request])
  let texts = (request.results ?? []).compactMap {$0.topCandidates(1).first?.string}
  let data = try JSONSerialization.data(withJSONObject:["file":path,"lines":texts],options:[.sortedKeys])
  print(String(data:data,encoding:.utf8)!)
 } catch { fputs("OCR ERROR \(path): \(error)\n",stderr); exit(1) }
}
