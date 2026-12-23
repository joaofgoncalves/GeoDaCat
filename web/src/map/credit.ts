/** Credits come from strangers, and the map takes them for HTML. */
export const asText = (credit: string) =>
  credit.slice(0, 300).replace(/[&<>"']/g, (sign) => `&#${sign.charCodeAt(0)};`);
