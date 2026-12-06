import { useCallback, useEffect, useRef, useState } from 'react'

// Fetch now, then every `ms` milliseconds while the tab is visible. ms = 0 fetches once.
// Answers that arrive out of order are dropped, so the screen never jumps back to older data.
export function usePoll(fetcher, deps = [], ms = 5000) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const fn = useRef(fetcher)
  fn.current = fetcher
  const seq = useRef(0)

  const reload = useCallback(async () => {
    const mine = ++seq.current
    try {
      const data = await fn.current()
      if (mine === seq.current) setState({ data, error: null, loading: false })
    } catch (error) {
      if (mine === seq.current) setState((s) => ({ ...s, error, loading: false }))
    }
  }, [])

  useEffect(() => {
    setState({ data: null, error: null, loading: true })
    reload()
    if (!ms) return undefined
    const t = setInterval(() => {
      if (!document.hidden) reload()
    }, ms)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, ms])

  return { ...state, reload }
}
