function editionKey(value: string) {
  const digits = value.trim().replace(/^ISBN(?:-1[03])?:?\s*/i, '').replace(/[\s-]/g, '').toUpperCase()
  if (/^\d{9}[\dX]$/.test(digits)) {
    const total = [...digits].reduce((sum, c, i) => sum + (10-i)*(c==='X' ? 10 : Number(c)), 0)
    if (total % 11 === 0) return '978' + digits.slice(0, 9)
  }
  if (/^97[89]\d{10}$/.test(digits)) {
    const total = [...digits].reduce((sum, c, i) => sum + Number(c)*(i%2===0 ? 1 : 3), 0)
    if (total % 10 === 0) return digits.slice(0, 12)
  }
  return ''
}

export function matchesCatalogue(book: {id:number; title:string; author:string; category:string;
  branch:string; isbn?:string|null; publisher?:string|null}, query: string) {
  const key = editionKey(query)
  if (key) return key === editionKey(book.isbn || '')
  return [book.id,book.title,book.author,book.category,book.branch,book.publisher,book.isbn]
    .join(' ').toLowerCase().includes(query.trim().toLowerCase())
}
