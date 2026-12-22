type Cell = string | number

/** Excel runs a cell that starts with one of these. Customers write some of this text, so it is made plain. */
const harmless = (cell: Cell) => (typeof cell === 'string' && /^[=+\-@\t\r]/.test(cell) ? `'${cell}` : String(cell))
const quote = (cell: Cell) => `"${harmless(cell).replaceAll('"', '""')}"`

/** Save rows as a file that opens cleanly in Excel, ₹ and all. */
export function downloadCsv(name: string, rows: readonly (readonly Cell[])[]) {
  const text = `\uFEFF${rows.map((row) => row.map(quote).join(',')).join('\r\n')}`
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}
