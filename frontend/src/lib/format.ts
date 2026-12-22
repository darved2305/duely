const rupees = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })

/** ₹1,67,610 */
export const formatMoney = (amount: number) => rupees.format(amount)

/** ₹45.3 lakh, or ₹1.05 crore. Small amounts stay exact. */
export function formatMoneyShort(amount: number) {
  if (amount >= 10_000_000) return `₹${(amount / 10_000_000).toFixed(2)} crore`
  if (amount >= 100_000) return `₹${(amount / 100_000).toFixed(1)} lakh`
  return formatMoney(amount)
}

export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`

/** "a, b and c" */
export const joinList = (items: string[]) =>
  items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`

export const toSlug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, '-')
