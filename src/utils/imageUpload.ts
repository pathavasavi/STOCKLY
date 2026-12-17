import type { DocumentUploadPayload, VerificationDocType } from '../types/verification';

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(new Error('Failed to read selected file.'));
    reader.readAsDataURL(file);
  });
}

function normalizeImageToPngDataUrl(dataUrl: string): Promise<string | null> {
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      try {
        const size = 128;
        const canvas = document.createElement('canvas');
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext('2d');
        if (!ctx) {
          resolve(null);
          return;
        }
        ctx.drawImage(img, 0, 0, size, size);
        resolve(canvas.toDataURL('image/png'));
      } catch {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = dataUrl;
  });
}

export async function prepareDocumentUpload(
  file: File,
  docType: VerificationDocType,
  challengeConfirmed = false
): Promise<DocumentUploadPayload> {
  const dataUrl = await readFileAsDataUrl(file);
  const mime = file.type || (file.name.toLowerCase().endsWith('.pdf') ? 'application/pdf' : 'image/png');
  const isImage = mime.startsWith('image/');
  const normalizedPng = isImage ? await normalizeImageToPngDataUrl(dataUrl) : null;

  return {
    doc_type: docType,
    file_name: file.name,
    mime_type: mime,
    file_base64: dataUrl,
    normalized_png_base64: normalizedPng,
    challenge_code_confirmed: challengeConfirmed,
  };
}
