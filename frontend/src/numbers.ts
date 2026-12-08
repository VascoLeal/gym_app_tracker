// Reading numbers typed into text boxes. They check only that a box holds a
// number; whether the number makes sense for training is the server's call.

// Takes a comma as the decimal mark too ("1,25"), since phones set to
// Portuguese type one. Used with text inputs rather than number inputs, so
// it works the same on every phone. Null when the box is empty or isn't a
// number.
export function parseKg(text: string): number | null {
  const trimmed = text.trim();
  const value = Number(trimmed.replace(",", "."));
  return trimmed === "" || !Number.isFinite(value) ? null : value;
}

// A count such as reps: digits only, so "8.5", "-1" and "" are all null.
export function parseWholeNumber(text: string): number | null {
  const trimmed = text.trim();
  return /^\d+$/.test(trimmed) ? Number(trimmed) : null;
}
