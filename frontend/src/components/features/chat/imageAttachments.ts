import type { ChatImageAttachment, ChatImageMediaType } from "./types";

export const MAX_CHAT_IMAGES = 4;
export const MAX_CHAT_IMAGE_BYTES = 5 * 1024 * 1024;
export const MAX_CHAT_IMAGE_DIMENSION = 1280;

export const ACCEPTED_CHAT_IMAGE_TYPES: readonly ChatImageMediaType[] = [
  "image/jpeg",
  "image/png",
  "image/webp",
  "image/gif",
];

export const CHAT_IMAGE_ACCEPT_ATTR = ACCEPTED_CHAT_IMAGE_TYPES.join(",");

export function isSupportedChatImageType(type: string): type is ChatImageMediaType {
  return (ACCEPTED_CHAT_IMAGE_TYPES as readonly string[]).includes(type);
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        resolve(reader.result);
      } else {
        reject(new Error("Could not read image file."));
      }
    };
    reader.onerror = () => reject(new Error("Could not read image file."));
    reader.readAsDataURL(file);
  });
}

function estimateDataUrlBytes(dataUrl: string): number {
  const commaIdx = dataUrl.indexOf(",");
  if (commaIdx === -1) return dataUrl.length;
  const base64 = dataUrl.slice(commaIdx + 1);
  return Math.floor((base64.length * 3) / 4);
}

async function maybeResizeImage(
  dataUrl: string,
  mediaType: ChatImageMediaType,
): Promise<{ dataUrl: string; mediaType: ChatImageMediaType }> {
  if (mediaType === "image/gif" || typeof Image === "undefined" || typeof document === "undefined") {
    return { dataUrl, mediaType };
  }

  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      const { naturalWidth: width, naturalHeight: height } = img;
      if (!width || !height) {
        resolve({ dataUrl, mediaType });
        return;
      }
      const needsResize = Math.max(width, height) > MAX_CHAT_IMAGE_DIMENSION;
      const needsCompress = estimateDataUrlBytes(dataUrl) > 1.5 * 1024 * 1024;
      if (!needsResize && !needsCompress) {
        resolve({ dataUrl, mediaType });
        return;
      }
      const scale = needsResize ? MAX_CHAT_IMAGE_DIMENSION / Math.max(width, height) : 1;
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(width * scale));
      canvas.height = Math.max(1, Math.round(height * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        resolve({ dataUrl, mediaType });
        return;
      }
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const outputType: ChatImageMediaType = "image/jpeg";
      const compressed = canvas.toDataURL(outputType, 0.85);
      resolve({ dataUrl: compressed, mediaType: outputType });
    };
    img.onerror = () => resolve({ dataUrl, mediaType });
    img.src = dataUrl;
  });
}

export async function prepareChatImageAttachment(file: File): Promise<ChatImageAttachment> {
  if (!isSupportedChatImageType(file.type)) {
    throw new Error(`Unsupported image type (${file.type || "unknown"}). Use JPEG, PNG, WebP, or GIF.`);
  }
  if (file.size > MAX_CHAT_IMAGE_BYTES * 2) {
    throw new Error(`"${file.name}" is too large. Please choose an image under 10 MB.`);
  }

  const rawDataUrl = await readFileAsDataUrl(file);
  const { dataUrl, mediaType } = await maybeResizeImage(rawDataUrl, file.type);

  if (estimateDataUrlBytes(dataUrl) > MAX_CHAT_IMAGE_BYTES) {
    throw new Error(`"${file.name}" exceeds the 5 MB limit after compression.`);
  }

  const id =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `img-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

  return {
    id,
    dataUrl,
    mediaType,
    name: file.name || "image.jpg",
  };
}
