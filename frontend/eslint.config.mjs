import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // OCR engine copied from node_modules by scripts/copy-ocr-assets.mjs (third-party, minified)
    "public/tesseract/**",
    // ONNX runtime copied by scripts/copy-voice-runtime.mjs (third-party, minified)
    "public/ort/**",
  ]),
]);

export default eslintConfig;
