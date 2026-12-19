import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const fileEnv = loadEnv(mode, process.cwd(), '')
  const readVar = (key: string, ...aliases: string[]) => {
    for (const name of [...aliases, key, `VITE_${key}`]) {
      const value = process.env[name] ?? fileEnv[name]
      if (value !== undefined) return value
    }
    return undefined
  }

  const rawNetwork = readVar('SOLANA_NETWORK', 'VITE_SOLANA_NETWORK')?.trim().toLowerCase()
  const network = rawNetwork === 'devnet' ? 'devnet' : 'mainnet-beta'
  const rpcUrl =
    readVar('SOLANA_RPC_URL', 'VITE_SOLANA_RPC_URL')?.trim() ||
    (network === 'devnet' ? 'https://api.devnet.solana.com' : 'https://api.mainnet-beta.solana.com')
  const wsUrl =
    readVar('SOLANA_WS_URL', 'VITE_SOLANA_WS_URL')?.trim() ||
    rpcUrl.replace(/^https:/, 'wss:').replace(/^http:/, 'ws:')
  const rawApiUrl = readVar('API_URL', 'VITE_API_URL')?.trim() ?? ''
  const apiUrl =
    rawApiUrl && !/^https?:\/\//i.test(rawApiUrl) ? `https://${rawApiUrl}` : rawApiUrl

  const processEnvValues = {
    API_URL: apiUrl,
    SOLANA_NETWORK: network,
    SOLANA_RPC_URL: rpcUrl,
    SOLANA_WS_URL: wsUrl,
  }

  const processEnvPlugin = {
    name: 'veil-admin-process-env',
    enforce: 'pre' as const,
    transform(code: string, id: string) {
      if (!id.includes('/src/')) return null
      let output = code
      for (const [key, value] of Object.entries(processEnvValues)) {
        output = output.replaceAll(`process.env.${key}`, JSON.stringify(value))
      }
      return output === code ? null : { code: output, map: null }
    },
  }

  return {
    plugins: [processEnvPlugin, react(), tailwindcss()],
    server: {
      port: 5174,
    },
    define: {
      'process.env.API_URL': JSON.stringify(apiUrl),
      'process.env.SOLANA_NETWORK': JSON.stringify(network),
      'process.env.SOLANA_RPC_URL': JSON.stringify(rpcUrl),
      'process.env.SOLANA_WS_URL': JSON.stringify(wsUrl),
    },
  }
})
