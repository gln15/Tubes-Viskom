"use client";

import { ImageUp } from "lucide-react";
import { useState } from "react";
import { validateImageFile } from "@/lib/validation";

export function UploadDropzone({ fileName, onFile }: { fileName: string | null; onFile: (f: File) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const take = (file: File | undefined) => {
    if (!file) return;
    const msg = validateImageFile(file);
    setError(msg);
    if (!msg) onFile(file);
  };

  return (
    <div>
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          take(e.dataTransfer.files[0]);
        }}
        className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/40 hover:border-primary/70 ${
          dragging ? "border-primary bg-primary/5" : "border-border-strong"
        }`}
      >
        <ImageUp aria-hidden className="size-7 text-primary" />
        <span className="text-sm font-medium">{fileName ?? "Seret CXR ke sini atau pilih file"}</span>
        <span className="text-xs text-muted">JPG/PNG maks. 10 MB, atau DICOM maks. 25 MB</span>
        <input
          type="file"
          accept="image/png,image/jpeg,.dcm,.dicom,application/dicom"
          aria-describedby={error ? "upload-error" : undefined}
          className="sr-only"
          onChange={(e) => {
            take(e.target.files?.[0]);
            e.target.value = ""; // allow re-selecting the same file
          }}
        />
      </label>
      {error && (
        <p id="upload-error" role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
