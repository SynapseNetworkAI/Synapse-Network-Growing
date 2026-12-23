import { spawn } from 'node:child_process'

const services = new Set()
let stopping = false

function shutdown(code) {
  if (stopping) return
  stopping = true
  process.exitCode = code
  for (const child of services) {
    child.kill('SIGTERM')
    // Bound shutdown of the Uvicorn reloader and its worker to our own group.
    const timeout = setTimeout(() => {
      if (services.has(child)) {
        try {
          process.kill(-child.pid, 'SIGKILL')
        } catch (error) {
          if (error.code !== 'ESRCH') throw error
        }
      }
    }, 10000)
    timeout.unref()
  }
}

function start(command, args, options = {}) {
  const child = spawn(command, args, {
    detached: true,
    stdio: ['ignore', 'inherit', 'inherit'],
    ...options,
  })
  services.add(child)
  child.once('error', error => {
    console.error(error.message)
    services.delete(child)
    shutdown(1)
  })
  child.once('exit', code => {
    services.delete(child)
    shutdown(code ?? 1)
  })
}

for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
  process.on(signal, () => shutdown(0))
}

// start.sh loads OPS_DATABASE_URL from the root .env and checks PostgreSQL.
start('bash', ['scripts/local/start.sh'])
start(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--strictPort'], {
  cwd: 'dashboard',
  env: {
    ...process.env,
    OPS_DASHBOARD_API_PROXY_TARGET: process.env.OPS_DASHBOARD_API_PROXY_TARGET ||
      `http://127.0.0.1:${process.env.OPS_PORT || 9600}`,
  },
})
