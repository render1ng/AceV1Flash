// The interface languages, each named in itself, for the music page and the desktop setup page.
const LANGUAGE_NAMES = {
  "en": "English",
  "zh": "简体中文",
  "ja": "日本語",
  "ko": "한국어",
  "es": "Español",
  "fr": "Français",
  "pt-BR": "Português (Brasil)",
  "ru": "Русский",
  "ar": "العربية",
  "hi": "हिन्दी"
};

// Resolve a saved choice first, then the browser's ranked language preferences.
function preferredLanguage(codes, storageKey) {
  let saved;
  try { saved = localStorage.getItem(storageKey); } catch { /* Storage is optional. */ }
  const choices = [saved, ...(navigator.languages || []), navigator.language];
  for (const choice of choices) {
    if (typeof choice !== "string") continue;
    const base = choice.toLowerCase().split("-")[0];
    const match = codes.find(code => code.toLowerCase().split("-")[0] === base);
    if (match) return match;
  }
  return "en";
}
