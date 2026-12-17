function parseFormula(input) {
  const counts = new Map()
  const formula = input.trim().replace(/[₀-₉]/g, c => c.charCodeAt(0) - 8320)
  if (!formula) throw Error('请输入化学式')
  for (const fragment of formula.split(/[·*]/)) {
    const part = fragment.trim()
    let i = 0
    function number() {
      const token = /^[\d.]+/.exec(part.slice(i))?.[0]
      if (!token) return 1
      i += token.length
      const value = Number(token)
      if (!Number.isFinite(value) || value <= 0) throw Error('下标和系数必须是正数，请检查小数点')
      return value
    }
    function merge(target, source, factor) {
      for (const [symbol, count] of source)
        target.set(symbol, (target.get(symbol) || 0) + count * factor)
    }
    const factor = number()
    const stack = [{ group: new Map() }]
    while (i < part.length) {
      const c = part[i++]
      const current = stack[stack.length - 1]
      if (c === '(' || c === '[') {
        stack.push({ end: c === '(' ? ')' : ']', group: new Map() })
      } else if (c === ')' || c === ']') {
        if (current.end !== c) throw Error('括号不匹配')
        if (!current.group.size) throw Error('括号中缺少元素')
        stack.pop()
        merge(stack[stack.length - 1].group, current.group, number())
      } else if (/[A-Z]/.test(c)) {
        const start = i - 1
        while (i < part.length && /[a-z]/.test(part[i])) i++
        const symbol = part.slice(start, i)
        if (!Object.hasOwn(masses, symbol)) throw Error('质量表中没有 ' + symbol + '，请检查大小写（支持 H 至 Bi）')
        current.group.set(symbol, (current.group.get(symbol) || 0) + number())
      } else if (!/\s/.test(c)) throw Error('无法识别 “' + c + '”，元素符号须以大写字母开头')
    }
    if (stack.length !== 1) throw Error('左括号未闭合')
    if (!stack[0].group.size) throw Error('化学式片段缺少元素')
    merge(counts, stack[0].group, factor)
  }
  return counts
}

function calculate(counts, grams, known) {
  const rows = Array.from(counts, ([symbol, count]) => ({
    symbol, count, atomic: masses[symbol], relative: masses[symbol] * count
  }))
  const molar = rows.reduce((sum, row) => sum + row.relative, 0)
  if (!Number.isFinite(molar) || rows.some(row => !(row.relative > 0))) throw Error('化学式超出计算范围')
  if (!Number.isFinite(grams) || grams < 0) throw Error('请输入非负质量')
  for (const row of rows) row.fraction = row.relative / molar
  const total = known ? grams / rows.find(row => row.symbol === known).fraction : grams
  if (!Number.isFinite(total)) throw Error('总质量超出计算范围')
  for (const row of rows) row.needed = total * row.fraction
  return { molar, total, rows }
}
