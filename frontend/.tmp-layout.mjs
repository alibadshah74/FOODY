const pages = await (await fetch('http://127.0.0.1:9226/json')).json()
const page = pages.find((item) => item.type === 'page')
const socket = new WebSocket(page.webSocketDebuggerUrl)
let nextId = 0
const call = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++nextId
  const timeout = setTimeout(() => reject(new Error(`${method} timeout`)), 5000)
  const listener = (event) => {
    const message = JSON.parse(event.data)
    if (message.id !== id) return
    clearTimeout(timeout)
    socket.removeEventListener('message', listener)
    resolve(message.result)
  }
  socket.addEventListener('message', listener)
  socket.send(JSON.stringify({ id, method, params }))
})

await new Promise((resolve) => socket.addEventListener('open', resolve, { once: true }))
await call('Emulation.setDeviceMetricsOverride', { width: 390, height: 1600, deviceScaleFactor: 1, mobile: true })
const result = await call('Runtime.evaluate', {
  returnByValue: true,
  expression: `JSON.stringify({
    innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
    page: document.querySelector('.group-create-page').getBoundingClientRect().toJSON(),
    card: document.querySelector('.friends-card').getBoundingClientRect().toJSON(),
    summary: document.querySelector('.participants-card').getBoundingClientRect().toJSON(),
    info: document.querySelector('.group-info-card').getBoundingClientRect().toJSON(),
    header: document.querySelector('header').getBoundingClientRect().toJSON(),
    avatar: document.querySelector('header img').getBoundingClientRect().toJSON()
  })`,
})
console.log(result.result.value)
socket.close()
