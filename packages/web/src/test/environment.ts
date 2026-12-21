import { builtinEnvironments, type Environment } from 'vitest/environments'

// jsdom replaces AbortSignal, while Node 22 supplies Request/fetch. React
// Router passes the former to the latter during navigation. Keep this pair
// from the same realm so navigation and cancellation work in browser tests.
export default {
  ...builtinEnvironments.jsdom,
  async setup(global, options) {
    const { AbortController, AbortSignal } = global
    const environment = await builtinEnvironments.jsdom.setup(global, options)
    Object.assign(global, { AbortController, AbortSignal })
    return environment
  },
} satisfies Environment
