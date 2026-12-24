// Câu gốc viết bằng tiếng Việt ngay tại chỗ dùng. {tên} là chỗ trống để điền giá trị.
// Câu dịch nằm trong words/<ngôn ngữ>.json: một chuỗi, hoặc [một, nhiều] theo giá trị tên là n.
const tag = document.documentElement.lang, language = tag.slice(0, 2);
const words = language === "vi" ? {}
  : await fetch(new URL(`./words/${language}.json`, import.meta.url)).then((answer) => answer.json());

export const number = (value, digits = 0) => value.toLocaleString(tag, { minimumFractionDigits: digits, maximumFractionDigits: digits });

// Tiếng Pháp và tiếng Bồ Đào Nha coi mọi số nhỏ hơn 2 là số ít.
const single = (count) => count === 1 || (/fr|pt/.test(language) && count < 2);

export function t(message, values = {}) {
  let found = words[message] ?? message;
  if (Array.isArray(found)) found = found[single(values.n) ? 0 : 1];
  return found.replace(/\{(\w+)\}/g, (hole, name) => {
    const value = values[name] ?? hole;
    return typeof value === "number" ? number(value, value % 1 ? 1 : 0) : value;
  });
}
