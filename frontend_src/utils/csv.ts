/**
 * CSV a spreadsheet opens safely. Every cell is quoted (RFC 4180), and a cell a spreadsheet would read
 * as a formula (starting with =, +, -, @, a tab or a carriage return) gets a leading apostrophe, since
 * names and repair text can come from outside the home. A UTF-8 byte order mark makes Excel read
 * non-ASCII text, and the separator follows the number format: Excel splits on semicolons where
 * numbers use a decimal comma.
 */

const FORMULA_START = /^[=+\-@\t\r]/;

/** One cell, neutralized and quoted. */
export function csvCell(value: string): string {
  const safe = FORMULA_START.test(value) ? `'${value}` : value;
  return `"${safe.replace(/"/g, '""')}"`;
}

/** The separator Excel expects beside this decimal separator: a semicolon where numbers use a comma. */
export function csvSeparator(decimal: string): string {
  return decimal === "," ? ";" : ",";
}

/** A whole file: a byte order mark, then the header and rows, CRLF line ends. */
export function csvText(header: string[], rows: string[][], separator: string): string {
  return "\ufeff" + [header, ...rows].map((row) => row.map(csvCell).join(separator)).join("\r\n") + "\r\n";
}
