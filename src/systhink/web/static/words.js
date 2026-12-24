// Câu gốc viết bằng tiếng Việt ngay tại chỗ dùng. {tên} là chỗ trống để điền giá trị.
export const t = (message, values = {}) => message.replace(/\{(\w+)\}/g, (hole, name) => values[name] ?? hole);
