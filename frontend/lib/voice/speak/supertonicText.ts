// FILE: frontend/lib/voice/speak/supertonicText.ts | SUPERTONIC 3: TEXT -> MODEL INPUT (NO RUNTIME, TESTABLE)
//
// Port of UnicodeProcessor from web/helper.js, https://github.com/supertone-inc/supertonic
// (MIT licence, Copyright (c) 2025 Supertone Inc.). Must stay as the model expects it.

/** Text as the model expects it (port of UnicodeProcessor.preprocessText), wrapped in language tags. */
export function supertonicText(input: string, lang = 'en'): string {
  let text = input.normalize('NFKD');
  text = text.replace(/[\u{1F600}-\u{1F64F}\u{1F300}-\u{1F5FF}\u{1F680}-\u{1F6FF}\u{1F700}-\u{1F77F}\u{1F780}-\u{1F7FF}\u{1F800}-\u{1F8FF}\u{1F900}-\u{1F9FF}\u{1FA00}-\u{1FA6F}\u{1FA70}-\u{1FAFF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}\u{1F1E6}-\u{1F1FF}]+/gu, '');
  const replacements: Record<string, string> = {
    '–': '-', '‑': '-', '—': '-', '_': ' ', '“': '"', '”': '"', '‘': "'", '’': "'", '´': "'",
    '`': "'", '[': ' ', ']': ' ', '|': ' ', '/': ' ', '#': ' ', '→': ' ', '←': ' ',
  };
  for (const [k, v] of Object.entries(replacements)) text = text.replaceAll(k, v);
  text = text.replace(/[♥☆♡©\\]/g, '');
  for (const [k, v] of Object.entries({ '@': ' at ', 'e.g.,': 'for example, ', 'i.e.,': 'that is, ' })) text = text.replaceAll(k, v);
  text = text.replace(/ ,/g, ',').replace(/ \./g, '.').replace(/ !/g, '!').replace(/ \?/g, '?').replace(/ ;/g, ';').replace(/ :/g, ':').replace(/ '/g, "'");
  while (text.includes('""')) text = text.replace('""', '"');
  while (text.includes("''")) text = text.replace("''", "'");
  text = text.replace(/\s+/g, ' ').trim();
  if (!/[.!?;:,'")\]}…。」』】〉》›»]$/.test(text)) text += '.';
  return `<${lang}>${text}</${lang}>`;
}

/** Code points -> model ids (-1 for characters the model does not know), as the original. */
export function supertonicIds(text: string, indexer: number[]): number[] {
  const ids: number[] = [];
  for (let j = 0; j < text.length; j++) {
    const cp = text.codePointAt(j)!;
    ids.push(cp < indexer.length ? indexer[cp] : -1);
  }
  return ids;
}
